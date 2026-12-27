package part2structuredstreaming

import org.apache.spark.sql.{DataFrame, SparkSession}
import org.apache.spark.sql.functions._
import common._
import org.apache.spark.sql.streaming.Trigger
import scala.concurrent.duration._

object StreamingDataFrames {

  val spark = SparkSession.builder()
    .appName("Our first streams")
    .master("local[2]")
    .getOrCreate()

  def readFromSocket() = {
    // reading a DF
    val lines: DataFrame = spark.readStream
      .format("socket")
      .option("host", "localhost")
      .option("port", 12345)
      .load()

    // transformation
    val shortLines: DataFrame = lines.filter(length(col("value")) <= 5)

    // tell between a static vs a streaming DF
    println(shortLines.isStreaming)

    // consuming a DF
    val query = shortLines.writeStream
      .format("console")
      .outputMode("append")
      .start()

    // wait for the stream to finish
    query.awaitTermination()
  }

  def readFromFiles() = {
    val stocksDF: DataFrame = spark.readStream
      .format("csv")
      .option("header", "false")
      .option("dateFormat", "MMM d yyyy")
      .schema(stocksSchema)
      .load("src/main/resources/data/stocks")

    stocksDF.writeStream
      .format("console")
      .outputMode("append")
      .start()
      .awaitTermination()
  }

  def demoTriggers() = {
    val lines: DataFrame = spark.readStream
      .format("socket")
      .option("host", "localhost")
      .option("port", 12345)
      .load()

    // write the lines DF at a certain trigger
    lines.writeStream
      .format("console")
      .outputMode("append")
      .trigger(
        // micro-batch every 2 seconds (if a batch overruns, the next starts right after it; no new data = no batch), exactly once
        Trigger.ProcessingTime(2.seconds)
        // processes all data available at start (possibly in multiple micro-batches), then terminates, exactly once
        // the socket source does not support it: falls back to a single batch, which is usually empty
        // Trigger.AvailableNow()
        // experimental: long-running tasks, ~1 ms latency, at least once; 2 seconds = checkpoint interval, not a batch interval
        // Trigger.Continuous(2.seconds)
        // Spark 4.1+: long batches (default 5 minutes = checkpoint interval), records emitted as they arrive (ms latencies), exactly once processing
        // needs outputMode("update") and a supported source such as Kafka: it fails with the socket source used here
        // Trigger.RealTime()
      )
      .start()
      .awaitTermination()
  }

  def main(args: Array[String]): Unit = {
    demoTriggers()
  }
}
