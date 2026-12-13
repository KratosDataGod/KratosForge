# Kestrel Valve Works: findings

Keep this file with your portfolio. Nothing here is graded.

## Data problems found in the extracts

For each: which table, how many rows, how you found it (the query), and what your star does with it.

## Star schema

Each fact table's grain, the dimensions it relates to, and why quality relates to the dimensions and not to production runs.

## The many-to-many between products and suppliers

How the bridge works, which relationship filters in both directions, and why the supplier exposure rows don't add up to the total.

## Semi-additive inventory

Why closing inventory takes the last count and never a sum over dates.

## Performance

What was slow in the plant team's query and in the two SLOW measures, and what you changed.
