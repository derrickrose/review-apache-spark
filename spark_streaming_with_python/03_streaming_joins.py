# Before running the examples, open another terminal and run:
#   nc -lk 12345
# join_stream_with_stream also needs a second one, in its own terminal:
#   nc -lk 12346
# without them Spark fails with "Connection refused"
#
# then send JSON lines, e.g.
#   bands, port 12345:          {"id":1,"name":"AC/DC","hometown":"Sydney","year":1973}
#   guitar players, port 12346: {"id":1,"name":"Angus Young","guitars":[1],"band":1}

from pathlib import Path

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql.functions import col, from_json
from pyspark.sql.types import StructType

spark: SparkSession = (
    SparkSession.builder.appName("Streaming Joins").master("local[2]").getOrCreate()
)

# repo root -> data_stream/
DATA: Path = Path(__file__).resolve().parents[1] / "data_stream"

# inferSchema is ignored by the JSON reader (the schema is always inferred)
guitar_players: DataFrame = spark.read.json(str(DATA / "guitarPlayers"))
guitars: DataFrame = spark.read.json(str(DATA / "guitars"))
bands: DataFrame = spark.read.json(str(DATA / "bands"))

# joining static DFs
join_condition: Column = guitar_players["band"] == bands["id"]
guitarists_bands: DataFrame = guitar_players.join(bands, join_condition, "inner")
bands_schema: StructType = bands.schema


def join_stream_with_static() -> None:
    streamed_bands_df: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12345)
        .load()  # a DF with a single column "value" of type String
        # the socket only gives text: from_json turns the JSON string into real columns
        # (not needed when reading JSON files with format("json"), static or streaming)
        .select(from_json(col("value"), bands_schema).alias("band"))
        .selectExpr(
            "band.id as id",
            "band.name as name",
            "band.hometown as hometown",
            "band.year as year",
        )
    )

    # join happens PER BATCH: only the new stream rows are joined with the static DF
    # stateless: Spark remembers nothing between batches
    streamed_bands_guitarists_df: DataFrame = streamed_bands_df.join(
        guitar_players, guitar_players["band"] == streamed_bands_df["id"], "inner"
    )

    # restricted joins: only the STREAM side can keep its unmatched rows
    # why: "this static row has no match" is never final, the match may arrive in a later batch
    #
    # - stream.join(static)
    #     permitted:     inner, left outer, left_semi, left_anti
    #     not permitted: right outer, full outer
    #
    # - static.join(stream)
    #     permitted:     inner, right outer
    #     not permitted: left outer, full outer, left_semi, left_anti

    (
        streamed_bands_guitarists_df.writeStream.format("console")
        .outputMode("append")
        .start()
        .awaitTermination()
    )


# since Spark 2.3 we have stream vs stream joins
def join_stream_with_stream() -> None:
    streamed_bands_df: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12345)
        .load()  # a DF with a single column "value" of type String
        .select(from_json(col("value"), bands_schema).alias("band"))
        .selectExpr(
            "band.id as id",
            "band.name as name",
            "band.hometown as hometown",
            "band.year as year",
        )
    )

    streamed_guitarists_df: DataFrame = (
        spark.readStream.format("socket")
        .option("host", "localhost")
        .option("port", 12346)
        .load()
        .select(from_json(col("value"), guitar_players.schema).alias("guitar_player"))
        .selectExpr(
            "guitar_player.id as id",
            "guitar_player.name as name",
            "guitar_player.guitars as guitars",
            "guitar_player.band as band",
        )
    )

    # join stream with stream
    streamed_join: DataFrame = streamed_bands_df.join(
        streamed_guitarists_df,
        streamed_guitarists_df["band"] == streamed_bands_df["id"],
    )

    # stateful: Spark remembers the rows of BOTH streams, because the match may arrive in a later batch
    #
    # - inner: supported, watermarks optional (but without watermarks + time condition, the state grows forever)
    # - left outer / left_semi: supported, MUST have a watermark on the RIGHT + a time condition
    # - right outer: supported, MUST have a watermark on the LEFT + a time condition
    # - full outer: supported (since Spark 3.1), MUST have a watermark on one side + a time condition
    #
    # why: the watermark tells Spark when a match can no longer arrive, so it can output the row with nulls

    (
        streamed_join.writeStream.format("console")
        .outputMode("append")  # only append supported for stream vs stream join
        .start()
        .awaitTermination()
    )


if __name__ == "__main__":
    # join_stream_with_stream()
    join_stream_with_static()
