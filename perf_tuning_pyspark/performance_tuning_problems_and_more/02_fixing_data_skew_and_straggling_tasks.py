"""
Fixing Data Skews (PySpark port of part5boost/FixingDataSkews.scala)
"""

import random as random_module
import string
import time
from typing import List, Sequence, Tuple, TypeVar

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import DoubleType, StringType, StructField, StructType

T = TypeVar("T")
TOTAL_GUITARS = 40000
TOTAL_GUITAR_SALES = 2000000  # 200000 default for naive join duration about 2 minutes

spark = (
    SparkSession.builder.appName("Fixing Data Skews").master("local[*]").getOrCreate()
)

# deactivate broadcast joins
spark.conf.set("spark.sql.autoBroadcastJoinThreshold", -1)
spark.conf.set("spark.sql.adaptive.enabled", False)
# spark.conf.set("spark.sql.adaptive.skewJoin.enabled", True)
# spark.conf.set("spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes", "2500KB")
# spark.conf.set("spark.sql.adaptive.advisoryPartitionSizeInBytes", "500KB")
# spark.conf.set("spark.sql.adaptive.skewJoin.skewedPartitionFactor", 3)


# ---------------------------------------------------------------------------
# Data generation (port of common.DataGenerator)
# ---------------------------------------------------------------------------
class DataGenerator:
    random = random_module.Random()

    # -------------------------------------------------------------------
    # General data_stream generation
    # -------------------------------------------------------------------
    @classmethod
    def random_double(cls, limit: float) -> float:
        assert limit >= 0
        return cls.random.random() * limit

    @classmethod
    def random_long(cls, limit: int = 2**63 - 1) -> int:
        assert limit >= 0
        return cls.random.randrange(limit)

    @classmethod
    def random_int(cls, limit: int = 2**31 - 1) -> int:
        assert limit >= 0
        return cls.random.randrange(limit)

    @classmethod
    def random_int_between(cls, low: int, high: int) -> int:
        assert low <= high
        return cls.random.randrange(high - low) + low

    @classmethod
    def random_string(cls, n: int) -> str:
        return "".join(cls.random.choices(string.ascii_letters + string.digits, k=n))

    @classmethod
    def pick_from(cls, seq: Sequence[T]) -> T:
        assert len(seq) > 0
        return seq[cls.random_int(len(seq))]

    # -------------------------------------------------------------------
    # Guitars generation - fixing skewed data_stream lecture
    # -------------------------------------------------------------------
    guitar_model_set: List[Tuple[str, str]] = [
        ("Taylor", "914"),
        ("Martin", "D-18"),
        ("Takamine", "P7D"),
        ("Gibson", "L-00"),
        ("Tanglewood", "TW45"),
        ("Fender", "CD-280S"),
        ("Yamaha", "LJ16BC"),
    ]

    @classmethod
    def random_guitar_model(cls, uniform: bool = False) -> Tuple[str, str]:
        """
        Generates a tuple of (make, model) from the available set.
        If 'uniform' is False, it has a 50% chance of picking one pair, and 50% chance for all the others.
        """
        if not uniform and cls.random.random() < 0.5:
            idx = 0
        else:
            idx = cls.random.randrange(len(cls.guitar_model_set))
        return cls.guitar_model_set[idx]

    @classmethod
    def random_sound_quality(cls) -> float:
        return float(f"4.{cls.random.randrange(9)}")

    @classmethod
    def random_guitar_registration(cls) -> str:
        return cls.random_string(8)

    @classmethod
    def random_guitar_model_type(cls) -> str:
        return f"{cls.random_string(4)}-{cls.random_string(4)}"

    @classmethod
    def random_guitar_price(cls) -> int:
        return 500 + cls.random.randrange(1500)

    @classmethod
    def random_guitar(cls, uniform_dist: bool = False) -> Tuple[str, str, str, float]:
        """Row matching GUITAR_SCHEMA: (configurationId, make, model, soundScore)"""
        make, model = cls.random_guitar_model(uniform_dist)
        return (cls.random_guitar_model_type(), make, model, cls.random_sound_quality())

    @classmethod
    def random_guitar_sale(
        cls, uniform_dist: bool = False
    ) -> Tuple[str, str, str, float, float]:
        """Row matching GUITAR_SALE_SCHEMA: (registration, make, model, soundScore, salePrice)"""
        make, model = cls.random_guitar_model(uniform_dist)
        return (
            cls.random_guitar_registration(),
            make,
            model,
            cls.random_sound_quality(),
            float(cls.random_guitar_price()),
        )


# Scenario: a factory of handmade guitars (Taylor, Martin, Tanglewood...).
# A guitar row is a reference description with an "objective" sound score from 0 to 5 (factory / "new" score).
GUITAR_SCHEMA = StructType(
    [
        StructField("configurationId", StringType()),
        StructField("make", StringType()),
        StructField("model", StringType()),
        StructField("soundScore", DoubleType()),
    ]
)

# A guitar sale row describes a specific guitar (by registration) with its sound score
# (can be higher or lower than the "new" score) and the sale price on the store.
GUITAR_SALE_SCHEMA = StructType(
    [
        StructField("registration", StringType()),
        StructField("make", StringType()),
        StructField("model", StringType()),
        StructField("soundScore", DoubleType()),
        StructField("salePrice", DoubleType()),
    ]
)

guitars: DataFrame = spark.createDataFrame(
    [DataGenerator.random_guitar() for _ in range(TOTAL_GUITARS)], GUITAR_SCHEMA
)
guitar_sales: DataFrame = spark.createDataFrame(
    [DataGenerator.random_guitar_sale() for _ in range(TOTAL_GUITAR_SALES)],
    GUITAR_SALE_SCHEMA,
)

"""
  A Guitar is similar to a GuitarSale if
  - same make and model
  - abs(guitar.soundScore - guitarSale.soundScore) <= 0.1

  Problem:
  - for every Guitar, avg(sale prices of ALL SIMILAR GuitarSales)
  - Gibson L-00, config "sadfhja", sound 4.3,
    compute avg(sale prices of ALL GuitarSales of Gibson L-00 with sound quality between 4.2 and 4.4
"""

# UPDATE - Spark 4 AQE (Adaptive Query Execution) handles many skew cases automatically via
# spark.sql.adaptive.skewJoin.enabled (default true). AQE detects skewed partitions at runtime
# and splits them into smaller sub-partitions. Manual salting (shown below) is still needed when:
#   - AQE can't detect the skew (e.g. skew emerges after a non-equi join condition)
#   - the skew is in a non-join operation (aggregations, window functions)
#   - you need deterministic partition control


def naive_solution():
    g = guitars.alias("g")
    s = guitar_sales.alias("s")
    joined = (
        g.join(s, ["make", "model"])
        .where(F.abs(F.col("s.soundScore") - F.col("g.soundScore")) <= 0.1)
        .groupBy("configurationId")
        .agg(F.avg("salePrice").alias("averagePrice"))
    )

    joined.explain()
    return joined.count()


def no_skew_solution(total_salt):
    # salting interval 0-99
    exploded_guitars = guitars.withColumn(
        "salt",
        F.explode(F.array(*[F.lit(i) for i in range(total_salt)])),
        # when to use: small/medium total_salt, explicit and readable (literal array built on the driver)
        # alternative, same result: "salt", F.explode(F.sequence(F.lit(0), F.lit(total_salt - 1)))
        # when to use: large total_salt -> one short expression instead of a long list of literals
    ).alias(
        "g"
    )  # multiplying the guitars DF xSALT
    # big (skewed) side: deterministic salt from a hash of the unique registration,
    # stable across task retries / recomputation (unlike rand() or monotonically_increasing_id())
    salted_guitar_sales = guitar_sales.withColumn(
        "salt",
        F.pmod(F.xxhash64("registration"), F.lit(total_salt)).cast("int"),
        # pro: fully deterministic (depends only on the row's value), good spread, no extra pass
        # con: needs a unique (or near-unique) column; identical rows get the same salt
        # when to use: DEFAULT - whenever a unique column exists (production, retries possible);
        #   no unique column -> hash a near-unique combination, e.g. F.xxhash64("make", "model", "salePrice")
        #
        # alternative 1: "salt", (F.rand() * total_salt).cast("int")
        # pro: simplest, good random spread, no column needed
        # con: non-deterministic without a seed -> may differ on task retry / recomputation
        # when to use: no unique column + quick experiment / notebook / one-off job;
        #   add a seed F.rand(42) for repeatable runs (still depends on partition row order)
        #
        # alternative 2: "salt", (F.monotonically_increasing_id() % total_salt).cast("int")
        # pro: very even round-robin spread within each partition, no column needed
        # con: depends on row order inside partitions -> not guaranteed stable after a shuffle / recomputation
        # when to use: no unique column + need the most even spread + stable input order
        #   (e.g. straight after a file read, no shuffle before) - rarely better than the two above
        #
        # before salting at all: can the small side be broadcast (F.broadcast(guitars))? -> no salting needed;
        #   is AQE skew join on (spark.sql.adaptive.skewJoin.enabled)? -> it may split the skew for you
    ).alias("s")

    non_skewed_join = (
        exploded_guitars.join(salted_guitar_sales, ["make", "model", "salt"])
        .where(F.abs(F.col("s.soundScore") - F.col("g.soundScore")) <= 0.1)
        .groupBy("configurationId")
        .agg(F.avg("salePrice").alias("averagePrice"))
    )

    non_skewed_join.explain()
    return non_skewed_join.count()


def naive_solution_with_repartitioning(partition):
    guitars_df = guitars.repartition(partition, ["make", "model"])
    sales_df = guitar_sales.repartition(partition, ["make", "model"])
    g = guitars_df.alias("g")
    s = sales_df.alias("s")
    joined = (
        g.join(s, ["make", "model"])
        .where(F.abs(F.col("s.soundScore") - F.col("g.soundScore")) <= 0.1)
        .groupBy("configurationId")
        .agg(F.avg("salePrice").alias("averagePrice"))
    )

    joined.explain()
    return joined.count()


if __name__ == "__main__":
    # naive_solution()  # almost 2 minutes with 200_000 but 13 minutes with 2_000_000
    naive_solution()  # this time with aqe true 4 min with those confs
    # spark.conf.set("spark.sql.adaptive.enabled", True)
    # spark.conf.set("spark.sql.adaptive.skewJoin.enabled", True)
    # spark.conf.set("spark.sql.adaptive.skewJoin.skewedPartitionThresholdInBytes", "2500KB")
    # spark.conf.set("spark.sql.adaptive.advisoryPartitionSizeInBytes", "500KB")
    # spark.conf.set("spark.sql.adaptive.skewJoin.skewedPartitionFactor", 3)
    # 200_000 and 100 salt 28s
    # 2_000_000 and 5 salts 4.6 minutes
    # no_skew_solution(5)
    # 2_000_000 and 10 salts 4.8 minutes
    # no_skew_solution(10)
    # 2_000_000 and 100 salts 3.6 minutes
    # no_skew_solution(100)
    # 2_000_000 and 1000 salts 3.3 minutes   # this is the optimum actually
    # no_skew_solution(1000)
    # 2_000_000 and 10000 salts 6 minues
    # no_skew_solution(10000)
    # 2_000_000 and 2000 salts 3.7 minutes
    # no_skew_solution(2000)
    # 2_000_000 and 1500 salts 3.5 minutes
    # no_skew_solution(1500)
    # 2_000_000 and 500 salts 3.9 minutes
    # no_skew_solution(500)
    # 2_000_000 and 750 salts 3.4 munutes
    # no_skew_solution(750)

    time.sleep(1000000)  # keep the Spark UI (http://localhost:4040) alive
