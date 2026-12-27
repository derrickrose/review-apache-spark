# Before running any example, open another terminal and run:
#   nc -lk 12345
# without that Spark fails with "Connection refused"
# then type lines there to send them to the stream (numbers for numerical_aggregations).

from collections.abc import Callable

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

spark: SparkSession = (
    SparkSession.builder.appName("Streaming Aggregations")
    .master("local[2]")
    .getOrCreate()
)


def streaming_count() -> None:
    lines: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12345)
        .load()
    )

    line_count: DataFrame = lines.selectExpr("count(*) as line_count")

    # aggregations with distinct are not supported, whatever the output mode
    # - a count only remembers ONE number between batches (old count + new rows)
    # - a distinct would have to remember EVERY different value already seen
    # alternative: approx_count_distinct

    (
        line_count.writeStream.format("console")
        .outputMode(
            "complete"
        )  # aggregation without watermark: complete and update work, append does not
        .start()
        .awaitTermination()
    )


def numerical_aggregations(agg_function: Callable[[Column], Column]) -> None:
    lines: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12345)
        .load()
    )

    # aggregate here
    numbers: DataFrame = lines.select(F.col("value").cast("integer").alias("number"))
    aggregation_df: DataFrame = numbers.select(
        agg_function(F.col("number")).alias("agg_so_far")
    )

    (
        aggregation_df.writeStream.format("console")
        .outputMode("complete")
        .start()
        .awaitTermination()
    )


def group_names() -> None:
    lines: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12345)
        .load()
    )

    # counting occurrences of the "name" value
    names: DataFrame = (
        lines.select(F.col("value").alias("name"))
        .groupBy(F.col("name"))  # GroupedData
        .count()
    )

    (
        names.writeStream.format("console")
        .outputMode("complete")
        .start()
        .awaitTermination()
    )


if __name__ == "__main__":
    group_names()
    # streaming_count()
    # numerical_aggregations(F.sum)
