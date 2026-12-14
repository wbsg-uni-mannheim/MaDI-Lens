import re
from codes import norm_code

JUNK = re.compile(r'''^(
  \d{1,2}|\d{5,}|19\d\d|20[0-2]\d|7200|5400|5900|10000|15000|2280|2242|2260|22110|1080|1440|2160|4320|7680
 |inno3d|\d+(gbps|gbs|mbs|mm|mhz|ghz|bit|bits|w|k|rpm|krpm|mb|gb|tb|g|t|go|to|mo|x|hz|e|n|kn|in|inch|pcs|dp|hdmi|fan|fans|yr|yrs|y|m|gen|tbw|layer|l|nm|v|s|pin|d|th|nd|st|rd|ms|ma|a|kg|cm|lanes?)
 |(x|gen|pcie|pci|usb|sata|sas|m|v|ddr|gddr|lpddr|ps|hdmi|dp|r|w|g|nvme|type|ver|rev|win|pc|e|hd|fhd|uhd|ie|dx|directx|opengl|vr|cl|ip|sv|ti|d|gv|x\d)\d{1,2}[a-z]?
 |3d\d?|\d+x\d+|\d+x|4k\d*|8k|\d+[a-z]?/\d+.*
)$''', re.X | re.I)
CHIP = re.compile(r'^(gtx|rtx|gt|rx|wx|gv|r|p|rx\d)?\d{3,4}(ti|xt|s|super)?$', re.I)


def model_tokens(title, ptype, caps):
    """Short alphanumeric model designators in a title (P5, S4510, 860, X300, SN550, DT50, ...)."""
    t = (title or '').replace('\\', ' ')
    t = re.sub(r'(?i)\b(evo|qvo|pro)\+', r'\1 plus', t)
    t = re.sub(r'(?i)\d[\d,.]*\s*(/\s*[\d,.]+\s*)?(mb|gb)\s*/?\s*s\b|\d[\d,.]*\s*(mbps|mo/s)|sata\s*/?\s*600|\d+\s*mb\b|\d+\s*\*\s*\w+', ' ', t)
    out = set()
    for tok in re.split(r'[\s,;|()\[\]{}"“”/*]+', t):
        tok = tok.strip('.:-_#*!?+™®')
        if not tok or not re.search(r'\d', tok) or len(tok) > 8 or '.' in tok or ',' in tok:
            continue
        for part in tok.split('-'):
            low = part.lower().strip("'")
            if not low or not re.search(r'\d', low) or JUNK.match(low):
                continue
            if re.match(r'^\d+(gb|tb|mb|go|to)', low):
                continue
            if low in caps or re.sub(r'(gb|tb|g|t)$', '', low) in caps:
                continue
            if ptype == 'GPU' and CHIP.match(low):
                continue
            m = re.match(r'^(\d{3,4})(pro|plus|evo|qvo)$', low)
            out.add(norm_code(m.group(1) if m else low))
    return out
