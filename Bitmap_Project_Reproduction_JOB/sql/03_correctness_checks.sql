-- Direct SQL equality count: expected 164307.
SELECT count() FROM title WHERE production_year = 2012;

-- Single-component equality bitmap: expected 164307.
SELECT groupBitmapMerge(bitmap)
FROM bitmap_year_eq
WHERE value = 132;

-- Three-component equality bitmap for 2012 offset 132 = (3,4,0).
SELECT bitmapCardinality(bitmapAnd(bitmapAnd(
    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=0 AND value=3),
    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=1 AND value=4)),
    (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=2 AND value=0)
));

-- Direct SQL short range: expected 466027.
SELECT count() FROM title WHERE production_year BETWEEN 2010 AND 2012;

-- Three-component short range: offsets 130..132 = (3,3,4..5) OR (3,4,0).
SELECT bitmapCardinality(bitmapOr(
    bitmapAnd(bitmapAnd(
        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=0 AND value=3),
        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=1 AND value=3)),
        bitmapAndnot(
            (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_range WHERE component=2 AND value=5),
            (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_range WHERE component=2 AND value=3)
        )),
    bitmapAnd(bitmapAnd(
        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=0 AND value=3),
        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=1 AND value=4)),
        (SELECT groupBitmapMergeState(bitmap) FROM bitmap_year_466_eq WHERE component=2 AND value=0)
    )
));

-- Direct SQL wide range: expected 390619.
SELECT count() FROM title WHERE production_year BETWEEN 1990 AND 2000;

-- Combined predicate direct SQL check.
SELECT count()
FROM title
WHERE production_year BETWEEN 2010 AND 2012 AND kind_id = 7;
