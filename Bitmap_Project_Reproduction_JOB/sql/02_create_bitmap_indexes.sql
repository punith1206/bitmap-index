-- Run once on clean target tables. title must already be populated.

CREATE TABLE IF NOT EXISTS bitmap_year_eq
(
    value UInt16,
    bitmap AggregateFunction(groupBitmap, UInt32)
)
ENGINE = AggregatingMergeTree ORDER BY value;

INSERT INTO bitmap_year_eq
SELECT toUInt16(production_year - 1880), groupBitmapState(toUInt32(id))
FROM title
WHERE production_year IS NOT NULL
GROUP BY production_year;

CREATE TABLE IF NOT EXISTS bitmap_year_range
(
    value UInt16,
    bitmap AggregateFunction(groupBitmap, UInt32)
)
ENGINE = AggregatingMergeTree ORDER BY value;

INSERT INTO bitmap_year_range
SELECT toUInt16(t.threshold), groupBitmapMergeState(e.bitmap)
FROM bitmap_year_eq AS e
CROSS JOIN (SELECT arrayJoin(range(140)) AS threshold) AS t
WHERE e.value <= t.threshold
GROUP BY t.threshold;

CREATE TABLE IF NOT EXISTS bitmap_year_multi_eq
(
    component UInt8,
    value UInt8,
    bitmap AggregateFunction(groupBitmap, UInt32)
)
ENGINE = AggregatingMergeTree ORDER BY (component, value);

INSERT INTO bitmap_year_multi_eq
SELECT component, value, groupBitmapState(toUInt32(id))
FROM title
ARRAY JOIN
    [toUInt8(intDiv(production_year - 1880, 12)),
     toUInt8((production_year - 1880) % 12)] AS value,
    [toUInt8(0), toUInt8(1)] AS component
WHERE production_year IS NOT NULL
GROUP BY component, value;

CREATE TABLE IF NOT EXISTS bitmap_year_multi_range
(
    component UInt8,
    value UInt8,
    bitmap AggregateFunction(groupBitmap, UInt32)
)
ENGINE = AggregatingMergeTree ORDER BY (component, value);

INSERT INTO bitmap_year_multi_range
SELECT e.component, t.threshold, groupBitmapMergeState(e.bitmap)
FROM bitmap_year_multi_eq AS e
CROSS JOIN (SELECT arrayJoin(range(12)) AS threshold) AS t
WHERE e.value <= t.threshold
GROUP BY e.component, t.threshold;

CREATE TABLE IF NOT EXISTS bitmap_year_466_eq
(
    component UInt8,
    value UInt8,
    bitmap AggregateFunction(groupBitmap, UInt32)
)
ENGINE = AggregatingMergeTree ORDER BY (component, value);

INSERT INTO bitmap_year_466_eq
SELECT component, value, groupBitmapState(toUInt32(id))
FROM title
ARRAY JOIN
    [toUInt8(intDiv(production_year - 1880, 36)),
     toUInt8(intDiv(production_year - 1880, 6) % 6),
     toUInt8((production_year - 1880) % 6)] AS value,
    [toUInt8(0), toUInt8(1), toUInt8(2)] AS component
WHERE production_year IS NOT NULL
GROUP BY component, value;

CREATE TABLE IF NOT EXISTS bitmap_year_466_range
(
    component UInt8,
    value UInt8,
    bitmap AggregateFunction(groupBitmap, UInt32)
)
ENGINE = AggregatingMergeTree ORDER BY (component, value);

INSERT INTO bitmap_year_466_range
SELECT e.component, t.threshold, groupBitmapMergeState(e.bitmap)
FROM bitmap_year_466_eq AS e
CROSS JOIN
(
    SELECT tupleElement(p, 1) AS component, tupleElement(p, 2) AS threshold
    FROM
    (
        SELECT arrayJoin([
            (toUInt8(0),toUInt8(0)), (toUInt8(0),toUInt8(1)),
            (toUInt8(0),toUInt8(2)), (toUInt8(0),toUInt8(3)),
            (toUInt8(1),toUInt8(0)), (toUInt8(1),toUInt8(1)),
            (toUInt8(1),toUInt8(2)), (toUInt8(1),toUInt8(3)),
            (toUInt8(1),toUInt8(4)), (toUInt8(1),toUInt8(5)),
            (toUInt8(2),toUInt8(0)), (toUInt8(2),toUInt8(1)),
            (toUInt8(2),toUInt8(2)), (toUInt8(2),toUInt8(3)),
            (toUInt8(2),toUInt8(4)), (toUInt8(2),toUInt8(5))
        ]) AS p
    )
) AS t
WHERE e.component = t.component AND e.value <= t.threshold
GROUP BY e.component, t.threshold;

CREATE TABLE IF NOT EXISTS bitmap_kind_eq
(
    value UInt8,
    bitmap AggregateFunction(groupBitmap, UInt32)
)
ENGINE = AggregatingMergeTree ORDER BY value;

INSERT INTO bitmap_kind_eq
SELECT toUInt8(kind_id), groupBitmapState(toUInt32(id))
FROM title
GROUP BY kind_id;
