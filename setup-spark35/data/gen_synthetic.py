"""Seeded pathological dataset generator (plan §3, "Synthetic & pathological").

Every dataset is deterministic for a given --seed and written once (never regenerate rand()
inside a lab — see plan §3 skew-injection note).

    spark-submit gen_synthetic.py --kind zipf      --rows 1e9 --keys 1e6 --s 1.2 --dst s3a://lake/syn/zipf
    spark-submit gen_synthetic.py --kind hotkey    --rows 5e8 --keys 1e5 --hot-frac 0.9 --dst ...
    spark-submit gen_synthetic.py --kind multihot  --rows 5e8 --keys 1e5 --hot-keys 5 --hot-frac 0.6 --dst ...
    spark-submit gen_synthetic.py --kind uniform   --rows 1e9 --keys 1e7 --dst ...
    spark-submit gen_synthetic.py --kind nullheavy --rows 1e8 --keys 1e5 --null-frac 0.7 --dst ...
    spark-submit gen_synthetic.py --kind tinyfiles --rows 1e7 --files 1000000 --dst ...
    spark-submit gen_synthetic.py --kind mixedfiles --rows 1e8 --dst ...
    spark-submit gen_synthetic.py --kind nested    --rows 1e7 --fanout 50 --dst ...
    spark-submit gen_synthetic.py --kind wide      --rows 1e7 --cols 500 --dst ...
"""
import argparse
import math

from pyspark.sql import SparkSession, functions as F


def zipf_key(n_keys, s, seed):
    # Continuous power-law inverse CDF on [1, n] (approximates bounded Zipf(s); key 1 is hottest):
    # k = floor(((n^(1-s) - 1) * u + 1)^(1/(1-s)))
    u = F.rand(seed)
    if abs(s - 1.0) < 1e-9:
        return F.floor(F.pow(F.lit(float(n_keys)), u)).cast("long")
    a = 1.0 - s
    return F.floor(F.pow((F.lit(math.pow(n_keys, a)) - 1) * u + 1, F.lit(1.0 / a))).cast("long")


def base(spark, rows, parts):
    return spark.range(0, int(rows), numPartitions=parts).withColumnRenamed("id", "row_id")


def payload(df, seed):
    return (df.withColumn("amount", F.round(F.rand(seed + 1) * 1000, 2))
              .withColumn("ts", F.timestamp_seconds(F.lit(1_700_000_000) + (F.rand(seed + 2) * 31_536_000).cast("long")))
              .withColumn("category", (F.rand(seed + 3) * 20).cast("int"))
              .withColumn("text", F.sha2(F.col("row_id").cast("string"), 256)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", required=True,
                    choices=["zipf", "hotkey", "multihot", "uniform", "nullheavy", "tinyfiles", "mixedfiles", "nested", "wide"])
    ap.add_argument("--rows", type=float, default=1e8)
    ap.add_argument("--keys", type=float, default=1e6)
    ap.add_argument("--s", type=float, default=1.2, help="zipf exponent")
    ap.add_argument("--hot-frac", type=float, default=0.9)
    ap.add_argument("--hot-keys", type=int, default=1)
    ap.add_argument("--null-frac", type=float, default=0.7)
    ap.add_argument("--files", type=int, default=100_000)
    ap.add_argument("--fanout", type=int, default=50)
    ap.add_argument("--cols", type=int, default=500)
    ap.add_argument("--parts", type=int, default=400, help="generation parallelism")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--dst", required=True)
    a = ap.parse_args()

    spark = SparkSession.builder.appName(f"gen_{a.kind}").getOrCreate()
    n_keys = int(a.keys)
    df = base(spark, a.rows, a.parts)
    writer_parts = a.parts

    if a.kind == "uniform":
        df = df.withColumn("k", (F.rand(a.seed) * n_keys).cast("long"))
    elif a.kind == "zipf":
        df = df.withColumn("k", zipf_key(n_keys, a.s, a.seed))
    elif a.kind in ("hotkey", "multihot"):
        hot = (F.rand(a.seed + 10) * a.hot_keys).cast("long")          # hot keys are 0..hot_keys-1
        tail = (F.rand(a.seed + 11) * (n_keys - a.hot_keys)).cast("long") + a.hot_keys
        df = df.withColumn("k", F.when(F.rand(a.seed) < a.hot_frac, hot).otherwise(tail))
    elif a.kind == "nullheavy":
        df = df.withColumn("k", F.when(F.rand(a.seed) < a.null_frac, F.lit(None))
                                 .otherwise((F.rand(a.seed + 1) * n_keys).cast("long")))
    elif a.kind == "tinyfiles":
        df = df.withColumn("k", (F.rand(a.seed) * n_keys).cast("long"))
        writer_parts = a.files                                           # one file per partition
    elif a.kind == "mixedfiles":
        # ~90% of rows land in 10 big partitions, the rest spread over 5,000 tiny ones
        df = df.withColumn("k", (F.rand(a.seed) * n_keys).cast("long")) \
               .withColumn("_p", F.when(F.rand(a.seed + 5) < 0.9, (F.rand(a.seed + 6) * 10).cast("int"))
                                  .otherwise(10 + (F.rand(a.seed + 7) * 5000).cast("int")))
    elif a.kind == "nested":
        df = (df.withColumn("k", (F.rand(a.seed) * n_keys).cast("long"))
                .withColumn("items", F.transform(F.sequence(F.lit(1), (F.rand(a.seed + 8) * a.fanout * 2).cast("int") + 1),
                                                 lambda i: F.struct(i.alias("pos"),
                                                                    F.array(i, i * 2, i * 3).alias("sub"))))
                .withColumn("attrs", F.create_map(F.lit("src"), F.lit("gen"), F.lit("kind"), F.col("k").cast("string"))))
    elif a.kind == "wide":
        df = df.withColumn("k", (F.rand(a.seed) * n_keys).cast("long"))
        df = df.select("*", *[(F.rand(a.seed + 100 + i) * 1000).alias(f"c{i:03d}") for i in range(a.cols)])

    df = payload(df, a.seed)

    if a.kind == "mixedfiles":
        df = df.repartition(5010, "_p").drop("_p")
    else:
        df = df.repartition(writer_parts)
    df.write.mode("overwrite").parquet(a.dst)
    print(f"kind={a.kind} rows={int(a.rows)} keys={n_keys} -> {a.dst}")


if __name__ == "__main__":
    main()
