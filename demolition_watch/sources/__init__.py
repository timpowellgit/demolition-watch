"""Public data sources, with the access rules recorded next to the code.

The rule for this package: read only what is public, unauthenticated and
permitted. The AIC document API is reCAPTCHA-gated, `secure.toronto.ca`
returns 403 to non-browser clients, and `legdocs` is only fetched for the
committee codes robots.txt allows. See AGENTS.md.
"""
