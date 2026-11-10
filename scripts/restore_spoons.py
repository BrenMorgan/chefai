#!/usr/bin/env python3
"""Undo the pre-v1.13.54 spoon/cup conversion on stored ingredients.

Before v1.13.54 the URL importer converted *every* imperial measure to metric,
so "1 cup caster sugar" was stored as `qty=237, unit=ml` and "1 tbsp olive oil"
as `qty=15, unit=ml`. v1.13.54 keeps tbsp/tsp/cup as written, but rows already
in the database still carry the converted numbers.

This script walks ingredients stored in plain `ml`/`l` and works out whether a
cook-plausible spoon/cup amount would have rounded to exactly that number of
millilitres. It never guesses outside that window, and it ignores anything that
already has a real (non-volume) unit.

    # preview (writes a before/after report, changes nothing)
    venv/bin/python scripts/restore_spoons.py --db /tmp/copy.db --report out.txt

    # apply in place (take a DB backup first — backup.sh does that nightly)
    venv/bin/python scripts/restore_spoons.py --db ~/.local/share/recipes-server/recipes.db --apply

Exit codes: 0 ok, 1 usage/DB error, 2 nothing matched.
"""
import argparse
import sqlite3
import sys
from fractions import Fraction

# US customary, the units the importer used.
VOLUME = {"cup": 236.588, "tbsp": 14.7868, "tsp": 4.92892}

# Amounts a recipe actually writes down: halves/quarters/thirds and whole spoons.
# Rare eighths (3/8, 5/8, 7/8) are deliberately absent — they are almost always a
# rounding artefact rather than something a recipe card said.
FRACTIONS = ([Fraction(1, 8), Fraction(1, 4), Fraction(1, 3), Fraction(1, 2),
              Fraction(2, 3), Fraction(3, 4)]
             + [Fraction(n) for n in range(1, 13)]
             + [Fraction(n) + f for n in range(1, 13)
                for f in (Fraction(1, 4), Fraction(1, 3),
                          Fraction(1, 2), Fraction(2, 3), Fraction(3, 4))])

# Only the largest sensible unit is tried, so 237 ml becomes "1 cup" rather
# than "16 tbsp", and 15 ml becomes "1 tbsp" rather than "3 tsp".
THRESHOLDS = [("cup", Fraction(1, 4)), ("tbsp", Fraction(1)), ("tsp", Fraction(1, 8))]

# Two different real amounts can round to the same integer ml (2 ml is 1/4 tsp,
# 1/3 tsp or 1/2 tsp). If the candidates differ by more than a millilitre there
# is no way to tell what was written, so leave the row alone.
AMBIGUITY_ML = 0.5


def _fmt(n):
    n = Fraction(n).limit_denominator(8)
    if n.denominator == 1:
        return str(n.numerator)
    whole, rest = divmod(n, 1)
    if whole:
        return f"{whole.numerator} {rest.numerator}/{rest.denominator}"
    return f"{n.numerator}/{n.denominator}"


def _candidates(ml):
    return [(unit, n, float(n) * factor)
            for unit, factor in VOLUME.items()
            for n in FRACTIONS if round(float(n) * factor) == ml]


def guess(ml):
    """Return (qty, unit) whose rounding lands exactly on `ml`, else None."""
    if not ml or ml <= 0:
        return None
    found = _candidates(ml)
    if not found:
        return None
    volumes = [v for _, _, v in found]
    if max(volumes) - min(volumes) > AMBIGUITY_ML:
        return None
    for unit, minimum in THRESHOLDS:
        usable = [n for u, n, _ in found if u == unit and n >= minimum]
        if usable:
            return (float(min(usable)), unit)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True, help="path to recipes.db to inspect/rewrite")
    ap.add_argument("--apply", action="store_true", help="write the changes (default: preview only)")
    ap.add_argument("--report", help="write a before/after report to this file")
    args = ap.parse_args(argv)

    try:
        con = sqlite3.connect(args.db)
        con.row_factory = sqlite3.Row
        rows = con.execute(
            "SELECT i.id, i.qty, i.unit, i.name, r.title AS recipe "
            "FROM ingredients i LEFT JOIN recipes r ON r.id = i.recipe_id "
            "WHERE lower(i.unit) IN ('ml', 'l') ORDER BY i.recipe_id, i.id"
        ).fetchall()
    except sqlite3.Error as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    changes = []
    for row in rows:
        ml = round(row["qty"] * (1000 if row["unit"].lower() == "l" else 1))
        hit = guess(ml)
        if not hit:
            continue
        qty, unit = hit
        if unit == "cup" and qty > 1:
            unit = "cups"
        changes.append((row, qty, unit, ml))

    print(f"{len(rows)} ingredient(s) stored in ml/l; {len(changes)} look like a converted "
          f"cup/tbsp/tsp amount, {len(rows) - len(changes)} left alone (genuine metric).")
    if not changes:
        return 2

    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(f"{'id':>6}  {'old':>10}  {'new':<12} {'recipe':<34} ingredient\n")
            fh.write("-" * 100 + "\n")
            for row, qty, unit, ml in changes:
                old = f"{row['qty']:g} {row['unit']}"
                new = f"{_fmt(qty)} {unit}"
                fh.write(f"{row['id']:>6}  {old:>10}  {new:<12} "
                         f"{(row['recipe'] or '')[:34]:<34} {row['name'][:40]}\n")
            kept = [r for r in rows if r not in [c[0] for c in changes]]
            if kept:
                fh.write("\nleft unchanged (genuine metric):\n")
                for row in kept:
                    fh.write(f"{row['id']:>6}  {row['qty']:g} {row['unit']:>2}  "
                             f"{(row['recipe'] or '')[:34]:<34} {row['name'][:40]}\n")
        print(f"report written to {args.report}")

    if not args.apply:
        print("preview only — re-run with --apply to rewrite these rows.")
        return 0

    con.executemany("UPDATE ingredients SET qty = ?, unit = ? WHERE id = ?",
                    [(qty, unit, row["id"]) for row, qty, unit, _ in changes])
    con.commit()
    con.close()
    print(f"updated {len(changes)} ingredient(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
