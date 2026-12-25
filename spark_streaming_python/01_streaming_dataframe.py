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
        .load(str(DATA / "stocks"))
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

    # write the lines DF at a certain trigger
    (
        lines.writeStream.format("console")
        .outputMode("append")
        .trigger(
            processingTime="2 seconds"  # every 2 seconds run the query
            # availableNow=True  # processes all available data_stream (in multiple micro-batches), then terminates
            # continuous="2 seconds"  # long-running tasks, checkpoint every 2 seconds, low latencies, at least once
            # the Scala version uses Trigger.RealTime() (Spark 4.1+), which PySpark's trigger() does not expose (as of 4.1.1)
        )
        .start()
        .awaitTermination()
    )


if __name__ == "__main__":
    read_from_socket()
    # demo_triggers()
    # read_from_files()
