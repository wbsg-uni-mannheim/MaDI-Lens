"""bwrap command construction + preflight.

The spec is a pure argv builder so it unit-tests on any OS; only
``bwrap_preflight`` and actually running the command need Linux.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# System trees a Linux userland needs read-only. /lib64 and /etc may be
# absent on some distros — absent sources are skipped at build time.
DEFAULT_RO_SYSTEM = ("/usr", "/bin", "/sbin", "/lib", "/lib64", "/etc")


def python_runtime_roots(venv: Path) -> list[Path]:
    """The read-only trees a venv needs to actually run: the venv itself
    plus the base interpreter installation its ``pyvenv.cfg`` points at
    (a uv venv's bin/python is a SYMLINK into the uv-managed base, so binding
    the venv alone yields no working python)."""
    roots = [venv]
    cfg = venv / "pyvenv.cfg"
    if cfg.is_file():
        for line in cfg.read_text().splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "home" and value.strip():
                home = Path(value.strip())
                # 'home' is the bin dir of the base install; bind its root
                roots.append(home.parent if home.name == "bin" else home)
    return roots


@dataclass
class BwrapSpec:
    """One run's jail: what exists, what runs, with which env."""

    workspace: Path                     # rw, bound at the SAME absolute path
    state_dir: Path                     # rw: server state + (briefly) config
    ro_binds: list[Path] = field(default_factory=list)   # venvs, py bases
    ro_system: tuple = DEFAULT_RO_SYSTEM
    # (src, dest) ro binds where dest differs from src, emitted LAST so they
    # shadow anything ro_system/ro_binds already mounted (the capture hook
    # and the network relay script).
    ro_overrides: list[tuple[Path, Path]] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    command: list[str] = field(default_factory=list)
    # Expose the node's NVIDIA GPUs (the agent may fine-tune its own models
    # in the jail).
    gpu: bool = False
    # Paths INSIDE the rw workspace bound again read-only after it, so the
    # agent cannot chmod its way back to writing them (the task inputs; file
    # modes alone are owner-reversible).
    ro_inner: list[Path] = field(default_factory=list)
    # A host dir bound as /tmp instead of a tmpfs, so the capture can
    # snapshot it (the per-run /tmp is a snapshot root).
    tmp_dir: Path | None = None
    # (src, dest) rw binds, e.g. the capture daemon's socket.
    rw_binds: list[tuple[Path, Path]] = field(default_factory=list)
    # Own network namespace: only loopback inside (the network lock,
    # agent/sandbox/netjail.py).
    unshare_net: bool = False

    def to_argv(self) -> list[str]:
        argv = [
            "bwrap",
            "--die-with-parent",
            "--unshare-pid",
            *(["--unshare-net"] if self.unshare_net else []),
            "--proc", "/proc",
            "--dev", "/dev",
        ]
        argv += (["--bind", str(self.tmp_dir), "/tmp"] if self.tmp_dir
                 else ["--tmpfs", "/tmp"])
        for src in self.ro_system:
            if Path(src).exists():
                argv += ["--ro-bind", str(src), str(src)]
        for src in self.ro_binds:
            if Path(src).exists():
                argv += ["--ro-bind", str(src), str(src)]
        for src, dest in self.ro_overrides:
            if Path(src).exists():
                argv += ["--ro-bind", str(src), str(dest)]
        argv += gpu_bind_args() if self.gpu else []
        # same-path rw binds: broker file protocol and every recorded path
        # look identical from both sides of the boundary
        argv += ["--bind", str(self.workspace), str(self.workspace)]
        argv += ["--bind", str(self.state_dir), str(self.state_dir)]
        for src in self.ro_inner:
            argv += ["--ro-bind", str(src), str(src)]
        for src, dest in self.rw_binds:
            argv += ["--bind", str(src), str(dest)]
        argv += ["--clearenv"]
        for key in sorted(self.env):
            argv += ["--setenv", key, self.env[key]]
        argv += ["--", *self.command]
        return argv


def gpu_bind_args() -> list[str]:
    """bwrap args that make the node's NVIDIA GPUs usable inside the jail.

    Two things are load-bearing and both were established by probe, not by
    documentation:

    * ``/sys`` must be bound. Without it libcuda cannot read PCI topology and
      every CUDA call dies with "Error 304: OS call failed", even with all
      device nodes present. This was the ONLY missing piece — /proc/driver/nvidia
      and dropping --unshare-pid changed nothing.
    * EVERY ``/dev/nvidia*`` gets bound, not a guessed one. The batch system's cgroup is
      what actually restricts the job to its allocated device; binding
      /dev/nvidia0 when the allocation is a different card just fails.

    ``CUDA_VISIBLE_DEVICES`` still has to reach the jail: ``_jail_env`` in
    claudecode.py whitelists it by name like every other variable.
    """
    argv: list[str] = []
    for dev in sorted(Path("/dev").glob("nvidia*")):
        argv += ["--dev-bind", str(dev), str(dev)]
    if not argv:
        return []          # no GPU on this node; caller's preflight reports it
    if Path("/sys").exists():
        argv += ["--ro-bind", "/sys", "/sys"]
    return argv


def gpu_preflight(agent_python: Path) -> str | None:
    """None when the agent's interpreter sees a working CUDA device INSIDE a
    jail; otherwise the reason.

    Checked in the jail rather than on the bare node on purpose: torch works
    unjailed on a GPU node even where it fails in the jail, so the capability
    is verified where it is actually used.
    """
    if not Path(agent_python).is_file():
        return f"agent interpreter missing: {agent_python}"
    gpu_args = gpu_bind_args()
    if not gpu_args:
        return "no /dev/nvidia* on this node — not a GPU node?"

    binds: list[str] = []
    for src in DEFAULT_RO_SYSTEM:
        if Path(src).exists():
            binds += ["--ro-bind", src, src]
    for root in python_runtime_roots(Path(agent_python).parent.parent):
        if root.exists():
            binds += ["--ro-bind", str(root), str(root)]

    import os
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        argv = [
            "bwrap", "--die-with-parent", "--unshare-pid", "--proc", "/proc",
            "--dev", "/dev", "--tmpfs", "/tmp", *binds, *gpu_args,
            "--bind", tmp, tmp, "--clearenv",
            "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "HOME", tmp,
            "--setenv", "CUDA_VISIBLE_DEVICES",
            os.environ.get("CUDA_VISIBLE_DEVICES", "0"),
            "--", str(agent_python), "-c",
            "import torch;"
            "assert torch.cuda.is_available(), 'cuda unavailable';"
            "p = torch.cuda.get_device_properties(0);"
            "x = torch.randn(512, 512, device='cuda');"
            "assert (x @ x).sum().isfinite();"
            "print(f'{p.name}|sm_{p.major}{p.minor}|"
            "{p.total_memory / 1e9:.1f}GB')",
        ]
        try:
            probe = subprocess.run(argv, capture_output=True, text=True,
                                   timeout=180)
        except (subprocess.TimeoutExpired, OSError) as exc:
            return f"gpu probe not runnable: {exc}"

    if probe.returncode == 0:
        return None
    detail = (probe.stdout + probe.stderr).strip().replace("\n", " ")[-200:]
    return f"no usable GPU inside the jail: {detail}"


def bwrap_preflight() -> str | None:
    """None when bwrap can run here; otherwise the human-readable reason."""
    try:
        proc = subprocess.run(["bwrap", "--version"],
                              capture_output=True, text=True, timeout=10)
    except FileNotFoundError:
        return "bwrap not installed (Linux only; brew has no bubblewrap)"
    except (subprocess.TimeoutExpired, OSError) as exc:
        return f"bwrap not runnable: {exc}"
    if proc.returncode != 0:
        return f"bwrap --version failed: {proc.stderr.strip()[:200]}"
    # cheapest possible namespace check: run /bin/true inside a jail.
    # The binds come from DEFAULT_RO_SYSTEM rather than a second hardcoded
    # list: on distros where /lib64 is its own symlink (RHEL 9 x86_64)
    # omitting it hides the ELF loader, and EVERY binary in the jail
    # fails with a bare "No such file or directory" — a preflight that fails
    # on machines where the real jail works.
    probe_binds = []
    for src in DEFAULT_RO_SYSTEM:
        if Path(src).exists():
            probe_binds += ["--ro-bind", src, src]
    probe = subprocess.run(
        ["bwrap", "--die-with-parent", "--dev", "/dev", "--proc", "/proc",
         "--unshare-pid", *probe_binds, "--", "/bin/true"],
        capture_output=True, text=True, timeout=30,
    )
    if probe.returncode != 0:
        return ("bwrap namespace probe failed (unprivileged user "
                f"namespaces disabled?): {probe.stderr.strip()[:200]}")
    return None
