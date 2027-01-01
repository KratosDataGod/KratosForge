import uuid
# E07: keep silver.clicks up to date from bronze.clicks with a scheduled stream. `spark` is ready;
# run with Run, check with Check my work. This script plays two scheduled runs of the job,
# with the gateway delivering more clicks in between.

from pyspark.sql import functions as F


def run_silver():
    """One scheduled run of the silver job. Write it as a stream:
    - read bronze.clicks with spark.readStream;
    - drop crawler clicks: a user_agent containing "bot", in any case. A click with no user_agent
      is a real visitor: keep it;
    - keep click_id, user_id, page, clicked_at;
    - take what has arrived since the last run, write it to silver.clicks and stop:
      trigger(availableNow=True) with a checkpoint folder that stays the same on every run."""
    (spark.readStream.table("bronze.clicks")
        .where(F.col("user_agent").isNull() | ~F.lower(F.col("user_agent")).contains("bot"))
        .select("click_id", "user_id", "page", "clicked_at")
        .writeStream
        .option("checkpointLocation", f"Files/checkpoints/silver_clicks_{uuid.uuid4().hex[:8]}")
        .trigger(availableNow=True)
        .toTable("silver.clicks"))


run_silver()   # the 06:00 run

# The gateway delivers a late batch. Don't change this step.
if spark.read.table("bronze.clicks").where("arrival = 2").count() == 0:
    spark.read.table("landing.clicks_late").write.mode("append").saveAsTable("bronze.clicks")

run_silver()   # the 07:00 run
