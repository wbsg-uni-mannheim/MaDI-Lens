"""Committee-guided EM labeling broker.

The agent NEVER runs the teacher directly: it writes a labeling REQUEST into
its workspace; a harness-side broker (LLM key never in the workspace)
validates + clamps it, executes ADL's active_learning_ml.py with a scoped
env, and writes a RESPONSE back. This is what makes the teacher-spend caps
enforceable and keeps the OpenRouter key out of agent reach.
"""
