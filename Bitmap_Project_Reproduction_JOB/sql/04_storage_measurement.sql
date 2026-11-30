SELECT
    `table`,
    sum(rows) AS rows,
    formatReadableSize(sum(data_compressed_bytes)) AS compressed_size,
    formatReadableSize(sum(data_uncompressed_bytes)) AS uncompressed_size,
    formatReadableSize(sum(bytes_on_disk)) AS disk_size
FROM system.parts
WHERE database = 'adbms'
  AND active
  AND `table` IN (
      'bitmap_year_eq', 'bitmap_year_range',
      'bitmap_year_multi_eq', 'bitmap_year_multi_range',
      'bitmap_year_466_eq', 'bitmap_year_466_range',
      'bitmap_kind_eq'
  )
GROUP BY `table`
ORDER BY `table`;
