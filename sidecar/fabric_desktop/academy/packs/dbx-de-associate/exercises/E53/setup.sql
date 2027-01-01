-- Recorded stage metrics from one run of the nightly_orders job (run 8812), as the Spark UI's
-- stage pages showed them. Made up for this lab, the same every time. Sizes in MB, times in seconds.
-- task_median_s, task_p75_s and task_max_s are the Duration row of each stage's Summary Metrics.
CREATE TABLE stage_metrics (
    stage_id INTEGER,
    description VARCHAR,
    tasks INTEGER,
    duration_s INTEGER,
    input_mb DOUBLE,
    shuffle_read_mb DOUBLE,
    shuffle_write_mb DOUBLE,
    spill_memory_mb DOUBLE,
    spill_disk_mb DOUBLE,
    task_median_s DOUBLE,
    task_p75_s DOUBLE,
    task_max_s DOUBLE
);
INSERT INTO stage_metrics VALUES
    (1, 'Scan silver.orders',                      400,  95, 51200,     0, 18432,     0,    0,  9.0, 11.0,  14.0),
    (2, 'Scan silver.customers',                    40,  12,  1800,     0,   900,     0,    0,  1.0,  1.2,   6.0),
    (3, 'SortMergeJoin orders with customers',     200, 840,     0, 20480,  6144, 30720, 9216, 22.0, 30.0, 610.0),
    (4, 'HashAggregate sales by store',            200,  75,     0,  6144,   300,     0,    0,  4.0,  6.0,   9.0),
    (5, 'Window rank orders per customer',         200, 310,     0,  6144,  4096, 12288, 4096, 40.0, 48.0,  62.0),
    (6, 'Write gold.daily_sales',                   50,  64,     0,   300,     0,     0,    0,  1.1,  1.3,   1.6),
    (7, 'Scan silver.returns',                     100,  66,  2048,     0, 11264,     0,    0,  3.0,  4.0,   5.0),
    (8, 'Broadcast silver.stores',                   1,   3,     4,     0,     0,     0,    0,  3.0,  3.0,   3.0);
