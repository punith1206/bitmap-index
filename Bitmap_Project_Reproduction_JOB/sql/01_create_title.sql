CREATE DATABASE IF NOT EXISTS adbms;

CREATE TABLE IF NOT EXISTS title
(
    id Int32,
    title String,
    imdb_index Nullable(String),
    kind_id Int32,
    production_year Nullable(Int32),
    imdb_id Nullable(Int32),
    phonetic_code Nullable(String),
    episode_of_id Nullable(Int32),
    season_nr Nullable(Int32),
    episode_nr Nullable(Int32),
    series_years Nullable(String),
    md5sum Nullable(String)
)
ENGINE = MergeTree
ORDER BY id;
