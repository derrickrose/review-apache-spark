# Before running the socket examples (read_from_socket, demo_triggers), open another terminal and run:
#   nc -lk 12345
# without that it will fail connection refused on spark
# then type lines there to send them to the stream.

from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql.functions import col, length
from pyspark.sql.streaming import StreamingQuery
from pyspark.sql.types import (
    DateType,
    DoubleType,
    StringType,
    StructField,
    StructType,
)

spark: SparkSession = (
    SparkSession.builder.appName("Our first streams").master("local[2]").getOrCreate()
)

# repo root -> data_stream/
DATA: Path = Path(__file__).resolve().parents[1] / "data_stream"

stocks_schema: StructType = StructType(
    [
        StructField("company", StringType()),
        StructField("date", DateType()),
        StructField("value", DoubleType()),
    ]
)


def read_from_socket() -> None:
    # reading a DF
    lines: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12345)
        .load()
    )

    # transformation
    short_lines: DataFrame = lines.filter(length(col("value")) <= 5)

    # tell between a static vs a streaming DF
    print("isSTreaming", short_lines.isStreaming)

    # consuming a DF
    query: StreamingQuery = (
        short_lines.writeStream.format("console").outputMode("append").start()
    )

    # wait for the stream to finish
    query.awaitTermination()


def read_from_files() -> None:
    stocks_df: DataFrame = (
        spark.readStream.format("csv")
        .option("header", "false")
        .option("dateFormat", "MMM d yyyy")
        .schema(stocks_schema)
        .load(str(DATA / "input_stocks"))
    )

    (
        stocks_df.writeStream.format("console")
        .outputMode("append")
        .start()
        .awaitTermination()
    )


def demo_triggers() -> None:
    lines: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12345)
        .load()
    )

    # write the lines DF at a certain trigger (only one at a time)
    # "exactly once" below = what Spark can guarantee with a checkpointLocation, a replayable source (files, Kafka)
    # and an idempotent sink (files). NOT true for this socket -> console demo: after a crash, socket rows are lost
    (
        lines.writeStream.format("console")
        .outputMode("append")
        .trigger(
            # 1) PROCESSING TIME
            # "2 seconds" = how often a batch starts
            # no new data: no batch (except an empty first batch with the socket)
            # runs forever, exactly once
            processingTime="2 seconds"
            # 2) AVAILABLE NOW
            # no duration: processes everything already there (possibly in several batches), then stops
            # exactly once
            # use it with files: the socket source does not support it (single batch, usually empty)
            # availableNow=True
            # 3) CONTINUOUS (experimental)
            # "2 seconds" = how often Spark saves its progress (checkpoint), NOT how often it processes
            # each row is processed as soon as it arrives (~1 ms)
            # at least once: after a crash, rows since the last checkpoint are processed again
            # simple operations only (select, filter...), no aggregations
            # continuous="2 seconds"
            # 4) REAL TIME (Spark 4.1+, not available in PySpark 4.1.1)
            # "5 minutes" = how often Spark saves its progress (checkpoint), same idea as continuous
            # each row is processed as soon as it arrives (a few ms)
            # exactly once processing (the final output also depends on the sink)
            # needs outputMode("update") and a source such as Kafka (not socket)
            # realTime="5 minutes"
        )
        .start()
        .awaitTermination()
    )


if __name__ == "__main__":
    # read_from_socket()
    # demo_triggers()
    read_from_files()
