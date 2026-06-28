"""
Flat, single-colour weather icons (SVG strings).

They use `currentColor`, so each icon inherits the text colour of its band.
These are static constants (no user input) — safe to render with Jinja's |safe.
"""

_SVGS = {
    "sun": """
<svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round">
  <circle cx="32" cy="32" r="11" fill="currentColor" stroke="none"/>
  <g><path d="M32 6v8M32 50v8M6 32h8M50 32h8M14 14l6 6M44 44l6 6M50 14l-6 6M20 44l-6 6"/></g>
</svg>""",

    "day-cloudy": """
<svg viewBox="0 0 64 64" fill="currentColor">
  <g opacity="0.95">
    <circle cx="24" cy="22" r="9"/>
    <g stroke="currentColor" stroke-width="3" stroke-linecap="round" fill="none">
      <path d="M24 6v6M10 22h6M14 12l4 4M14 32l4-4"/>
    </g>
  </g>
  <path d="M44 30a11 11 0 0 0-21-3 9 9 0 0 0-2 17h22a8 8 0 0 0 1-14z"/>
</svg>""",

    "cloud": """
<svg viewBox="0 0 64 64" fill="currentColor">
  <path d="M46 28a12 12 0 0 0-23-3 10 10 0 0 0-2 19h24a8 8 0 0 0 1-16z"/>
</svg>""",

    "rain": """
<svg viewBox="0 0 64 64" fill="none">
  <path fill="currentColor" d="M46 26a12 12 0 0 0-23-3 10 10 0 0 0-2 19h24a8 8 0 0 0 1-16z"/>
  <g stroke="currentColor" stroke-width="3" stroke-linecap="round">
    <path d="M22 50l-3 6M34 50l-3 6M46 50l-3 6"/>
  </g>
</svg>""",

    "snow": """
<svg viewBox="0 0 64 64" fill="none">
  <path fill="currentColor" d="M46 26a12 12 0 0 0-23-3 10 10 0 0 0-2 19h24a8 8 0 0 0 1-16z"/>
  <g fill="currentColor"><circle cx="22" cy="53" r="2.4"/><circle cx="33" cy="53" r="2.4"/><circle cx="44" cy="53" r="2.4"/></g>
</svg>""",

    "storm": """
<svg viewBox="0 0 64 64" fill="none">
  <path fill="currentColor" d="M46 26a12 12 0 0 0-23-3 10 10 0 0 0-2 19h24a8 8 0 0 0 1-16z"/>
  <path fill="currentColor" d="M30 44l-6 10h6l-3 8 11-13h-6l4-5z"/>
</svg>""",

    "fog": """
<svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round">
  <path d="M14 26h32M10 36h40M16 46h30"/>
</svg>""",

    "moon": """
<svg viewBox="0 0 64 64" fill="currentColor">
  <path d="M40 8a22 22 0 1 0 16 36A20 20 0 0 1 40 8z"/>
</svg>""",
}


def icon_for(condition: str, is_night: bool = False) -> str:
    """Map a normalized condition keyword to an icon name."""
    c = (condition or "").lower()
    if "thunder" in c or "storm" in c:
        return "storm"
    if "snow" in c:
        return "snow"
    if "rain" in c or "drizzle" in c or "shower" in c:
        return "rain"
    if "fog" in c or "mist" in c or "haze" in c:
        return "fog"
    if "cloud" in c or "overcast" in c:
        return "day-cloudy" if not is_night else "cloud"
    # clear
    return "moon" if is_night else "sun"


def svg(name: str) -> str:
    """Return raw SVG markup for an icon name (falls back to sun)."""
    return _SVGS.get(name, _SVGS["sun"]).strip()
