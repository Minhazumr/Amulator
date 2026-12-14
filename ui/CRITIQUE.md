# Amulator UI directions

All tokenized CSS variables, real text, no AI renders. Agent-primary: semantic tree, MCP status, capability honesty, screenshot on demand.

## 01 Windows Fluent
Strength: familiar to Windows/low-end laptop owners, clear nav, trustworthy corporate feel, easy onboarding.
Weak: generic Microsoft clone risk, agent power hidden in side cards, less distinctive brand.

## 02 Material You
Strength: friendly, Android-native language, large touch targets, expressive but calm, best for non-developer owners and Bangladesh low-end users.
Weak: developer density low, logs/tree need secondary view, green palette must not become BASE-only branding.

## 03 Dark Developer
Strength: highest information density, MCP/tree/logs visible, token economy explicit, agents/developers feel at home, distinctive.
Weak: intimidating to casual users, dark-only, accessibility/contrast must be audited, phone becomes secondary.

## Recommendation
Ship **02 Material You shell with 03 developer panel as toggle**. Default friendly; one switch reveals tree/logs/MCP. Fluent tokens as Windows theme variant later. This serves human secondary users without hiding agent-primary power.

Directions 01/02/03 are static reference mockups with sample data and
disabled controls; `index.html` remains the combined prototype shell.
