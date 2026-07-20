"""Map the-odds-api team names to the prode DB teams."""

ALIASES = {
    "south korea": "korea republic", "korea republic": "korea republic",
    "usa": "united states", "united states": "united states",
    "ir iran": "iran", "iran": "iran",
    "cape verde": "cabo verde", "cabo verde": "cabo verde",
    "saudi arabia": "saudi arabia",
    "czechia": "czechia", "czech republic": "czechia",
    "dr congo": "congo dr", "congo dr": "congo dr", "democratic republic of congo": "congo dr",
    "ivory coast": "cote d'ivoire", "côte d'ivoire": "cote d'ivoire", "cote d'ivoire": "cote d'ivoire",
    "turkey": "turkiye", "türkiye": "turkiye", "turkiye": "turkiye",
}


def norm(name):
    n = (name or "").strip().lower()
    n = n.replace("&", "and")
    return ALIASES.get(n, n)


def build_lookup(db_teams):
    """Return {normalized_name: team_dict} and {code: team_dict}."""
    by_name, by_code = {}, {}
    for t in db_teams:
        by_name[norm(t["name"])] = t
        by_code[t["code"].upper()] = t
    return by_name, by_code


def resolve(name, by_name, by_code):
    t = by_name.get(norm(name))
    if t:
        return t
    # last resort: prefix / contains match
    nn = norm(name)
    for k, v in by_name.items():
        if k.startswith(nn) or nn.startswith(k) or nn in k or k in nn:
            return v
    return None
