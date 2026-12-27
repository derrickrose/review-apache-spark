# Postgres command line (psql) cheatsheet

## Connect

```bash
# open psql in the rtjvm database
docker exec -it sparkstreaming-postgres psql -U docker -d rtjvm

# run one command without entering psql
docker exec sparkstreaming-postgres psql -U docker -d rtjvm -c "SELECT count(*) FROM cars;"
```

### Or: enter the container first, choose the database later

```bash
# 1. enter the container with bash
docker exec -it sparkstreaming-postgres bash

# 2. inside bash: list the databases
psql -U docker -l

# 3. open psql, with or without choosing the database
psql -U docker            # no database given: opens the one named like the user (docker)
psql -U docker -d rtjvm   # opens rtjvm directly
```

Then, inside psql, choose or change the database at any time:

```
\l            list the databases
\c rtjvm      switch to rtjvm, the prompt becomes rtjvm=#
\conninfo     check which database you are in
\dt           list its tables
```

`\q` = leave psql (back to bash), then `exit` = leave the container

`\dt` does not show your table? You are probably in the wrong database: check the prompt.

## Read the prompt

| Prompt | Meaning |
|---|---|
| `rtjvm=#` | ready for a new command |
| `rtjvm-#` | query not finished: add `;` or press Ctrl+C |
| `rtjvm'#` | a `'` is not closed: close it or press Ctrl+C |
| `rtjvm"#` | a `"` is not closed: close it or press Ctrl+C |

## Explore (`\d` = describe)

`\` commands do not need a `;`

| psql | MySQL | What it does |
|---|---|---|
| `\l` | `SHOW DATABASES;` | list the databases |
| `\c rtjvm` | `USE rtjvm;` | switch database |
| `\conninfo` | `status` | current database, user, port |
| `\d` | | list tables, views and sequences |
| `\dt` | `SHOW TABLES;` | list the tables |
| `\dt+` | | same, with the size |
| `\d cars` | `DESCRIBE cars;` | columns, indexes, foreign keys |
| `\d+ cars` | | same, with more details |
| `\dn` | | list the schemas |
| `\dv` | | list the views |
| `\di` | `SHOW INDEX FROM cars;` (one table) | list the indexes |
| `\df` | | list the functions |
| `\du` | | list the users (roles) |

## Display and shortcuts

| Command | What it does |
|---|---|
| `\x` | rows shown vertically (again to turn off), like `\G` in MySQL |
| `\timing` | show how long each query takes (again to turn off) |
| `\watch 2` | run the last query every 2 seconds (Ctrl+C to stop), useful with streaming |
| Up arrow | previous command |
| Tab | complete a table or column name |
| Ctrl+C | cancel the current command |
| `q` | leave a long result |

## SQL: read

Always end with `;`

```sql
SELECT count(*) FROM cars;
SELECT * FROM cars LIMIT 5;

-- names with capitals need double quotes, text needs single quotes
SELECT "Name", "Horsepower" FROM cars WHERE "Origin" = 'USA' LIMIT 5;

-- group
SELECT "Origin", count(*) FROM cars GROUP BY "Origin" ORDER BY count(*) DESC;
```

## SQL: create and change

Use lowercase names in your own tables: no double quotes needed

```sql
CREATE TABLE cars_demo (
    id         INT PRIMARY KEY,   -- unique, never NULL
    name       TEXT NOT NULL,
    horsepower INT
);

INSERT INTO cars_demo (id, name, horsepower) VALUES (1, 'ford torino', 140), (2, 'bmw 2002', 113);

UPDATE cars_demo SET horsepower = 150 WHERE id = 1;   -- without WHERE: changes ALL the rows
DELETE FROM cars_demo WHERE id = 2;                   -- without WHERE: deletes ALL the rows
```

## Upsert: insert, or update if it already exists

Running it twice gives the same result: this is how to avoid duplicates when Spark runs a batch again

```sql
INSERT INTO cars_demo (id, name, horsepower) VALUES (1, 'ford torino', 160)
ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, horsepower = EXCLUDED.horsepower;
```

- needs a `PRIMARY KEY` or `UNIQUE` on the column in `ON CONFLICT`
- `EXCLUDED` = the new row you tried to insert
- `ON CONFLICT (id) DO NOTHING` = keep the old row
- MySQL: `ON DUPLICATE KEY UPDATE`
- Spark 3.5 JDBC has no upsert mode: write to a normal helper table (staging),
  then run `INSERT INTO ... SELECT ... ON CONFLICT ...`

## Undo a mistake: transactions

```sql
BEGIN;
DELETE FROM cars_demo;
SELECT count(*) FROM cars_demo;   -- 0
ROLLBACK;                         -- undo everything since BEGIN, or COMMIT; to keep it
```

Without `BEGIN`, each command is saved immediately: no undo

## Slow query

```sql
EXPLAIN ANALYZE SELECT * FROM cars_demo WHERE name = 'ford torino';   -- runs the query and shows how

CREATE INDEX cars_demo_name_idx ON cars_demo (name);
```

- `Seq Scan` = reads the whole table (normal on a small table)
- `Index Scan` = uses an index
- careful: `EXPLAIN ANALYZE` really runs the query, so a `DELETE` really deletes (`EXPLAIN` alone does not run it)
- an index can make searches on its column much faster, but makes writes a bit slower

## Delete

```sql
TRUNCATE TABLE cars_demo;          -- remove all the rows, keep the table
DROP TABLE IF EXISTS cars_demo;    -- remove the table
```

## Help

| psql | What it does |
|---|---|
| `\?` | list the psql commands |
| `\h` | list the SQL commands |
| `\h SELECT` | syntax of one SQL command |
| `\q` | quit |

---

# Less often

## Files

Paths are inside the container, not on your computer

| psql | What it does |
|---|---|
| `\i /tmp/file.sql` | run a SQL file |
| `\copy cars TO '/tmp/cars.csv' CSV HEADER` | export a table to CSV |
| `\copy cars FROM '/tmp/cars.csv' CSV HEADER` | import a CSV (adds the rows) |

```bash
# copy a file from the container to your computer
docker cp sparkstreaming-postgres:/tmp/cars.csv .
```

## Size and running queries

```sql
SELECT pg_size_pretty(pg_total_relation_size('cars'));

SELECT pid, state, query FROM pg_stat_activity WHERE state = 'active';
```
