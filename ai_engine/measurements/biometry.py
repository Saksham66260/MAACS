import math

from scipy.stats import norm

REFERENCE = "INTERGROWTH-21st Fetal Growth Standards (Papageorghiou et al., Lancet 2014)"


def hc_reference(ga_weeks):
    ga = float(ga_weeks)
    lg = math.log(ga)
    mean = -28.2849 + 1.69267 * ga ** 2 - 0.397485 * ga ** 2 * lg
    sd = 1.98735 + 0.0136772 * ga ** 3 - 0.00726264 * ga ** 3 * lg + 0.000976253 * ga ** 3 * lg ** 2
    return mean, sd


def ac_reference(ga_weeks):
    ga = float(ga_weeks)
    lg = math.log(ga)
    mean = -81.3243 + 11.6772 * ga - 0.000561865 * ga ** 3
    sd = -4.36302 + 0.121445 * ga ** 2 - 0.0130256 * ga ** 3 + 0.00282143 * ga ** 3 * lg
    return mean, sd


REFERENCES = {"HC": hc_reference, "AC": ac_reference}


def z_score(measurement, value_mm, ga_weeks):
    reference = REFERENCES.get(measurement)
    if reference is None or value_mm is None or ga_weeks is None:
        return None
    mean, sd = reference(ga_weeks)
    if sd <= 0:
        return None
    z = (value_mm - mean) / sd
    return {
        "z": round(z, 4),
        "centile": round(float(norm.cdf(z) * 100.0), 2),
        "expected_mm": round(mean, 2),
        "reference_sd_mm": round(sd, 3),
        "reference": REFERENCE,
    }


def ga_from_hc(hc_mm):
    if hc_mm is None or hc_mm <= 0:
        return None
    days = math.exp(0.05970 * math.log(hc_mm) ** 2 + 0.000000006409 * hc_mm ** 3 + 3.3258)
    return {
        "weeks": round(days / 7.0, 2),
        "days": round(days, 1),
        "formula": "INTERGROWTH-21st HC dating (Papageorghiou et al., UOG 2016)",
    }


def format_ga(weeks):
    if weeks is None:
        return None
    total_days = int(round(weeks * 7))
    return f"{total_days // 7}w {total_days % 7}d"
