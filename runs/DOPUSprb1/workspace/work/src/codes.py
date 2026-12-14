import re
GENERIC = re.compile(r'''^(
  \d+(\.\d+)?(tb|gb|mb|g|t|go|to|k|rpm|krpm|mm|cm|mhz|ghz|w|bit|bits|mbps|gbps|mb/s|gb/s|mbs|gbs|mo|x|p|hz|pcs|in|inch|nm|gen\d?|e|l|layer|layers|iops|tbw|hr|hrs|yr|yrs|year|years|v)?
 |(pcie?|pci-?e?|gen|usb|sata|sas|ddr|gddr|lpddr|nvme|m\.?2|hdmi|dp|dvi|x|hbm|v|mlc|tlc|qlc|rev|type|win|windows|ps|ps\d|xbox|ver|series|ultra|ie)\d.*
 |\d+x\d*|x\d+|\d+(\.\d+)?x\d*|\d+k\d*|\d+[a-z]{0,2}/\d+[a-z]{0,2}.*
 |(gtx|rtx|gt|rx|wx|gv|p|vega|hd|r)\d{2,4}(ti|xt|s|super)?|\d{3,4}(ti|xt|s)
 |\d{3,4}(mb|gb)/s.*|\d+bit|\d+-bit|\d+(gb|tb)\w*|4k\d*.*|8k|3d|2d|\d+g\w?
)$''', re.X | re.I)

BAD = re.compile(r'inch|sata|hdmi|year|mbps|mb/s|gb/s|gbps|^\d+x|dvi|displayport|^\d+(gb|tb|mb)|^r\d+w\d+|inno3d|^\d+-?(pin|bit|fan)', re.I)

def norm_code(t):
    return re.sub(r'[^A-Z0-9]', '', t.upper())

def codes_from(text):
    if not text:
        return set()
    t = text.replace('\\', ' ')
    t = re.sub(r'(\w) -(?=\w)', r'\1-', t)  # "Dual -RTX2070S" -> "Dual-RTX2070S"
    out = set()
    for tok in re.split(r'[\s,;|()\[\]{}"“”]+', t):
        tok = tok.strip('.:-_/#*!?+')
        if len(tok) < 5:
            continue
        if not (re.search(r'\d', tok) and re.search(r'[A-Za-z]', tok)):
            continue
        if GENERIC.match(tok) or BAD.search(tok):
            continue
        n = norm_code(tok)
        if len(n) < 5:
            continue
        out.add(n)
        # also add the part before region suffixes
        m = re.match(r'^(.+?)(/EU|/AM|/WW|-EU|-WW|-AM|-WESN|-WESE|-WEMEA|/EMEA)$', tok, re.I)
        if m and len(norm_code(m.group(1))) >= 6:
            out.add(norm_code(m.group(1)))
    return out

def record_codes(n):
    c = codes_from(n.get('title')) | codes_from(n.get('model_number'))
    return c


def strip_codes(text, codeset):
    """Remove part-number tokens (members of codeset) from a title."""
    if not text:
        return ''
    t = text.replace('\\', ' ')
    t = re.sub(r'(\w) -(?=\w)', r'\1-', t)
    out = []
    for tok in re.split(r'([\s,;|()\[\]{}"“”]+)', t):
        core = tok.strip('.:-_/#*!?+')
        n = norm_code(core)
        m = re.match(r'^(.+?)(/EU|/AM|/WW|-EU|-WW|-AM|-WESN|-WESE|-WEMEA|/EMEA)$', core, re.I)
        if n in codeset or (m and norm_code(m.group(1)) in codeset):
            out.append(' ')
        else:
            out.append(tok)
    return ''.join(out)
