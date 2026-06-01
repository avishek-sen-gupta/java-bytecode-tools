# CProver / JBMC Integration Setup

The `bytecode-cprover` module provides integration with [CBMC/JBMC](https://www.cprover.org/jbmc/) via the CProver API. It is **not built by default** — the standard `mvn package` build has no dependency on it.

## When you need this

Only if you are working with code that calls `org.cprover.CProver` methods (e.g. `assume`, `nondetInt`). The `bytecode-cprover` module contains `JbmcTest.java` as an example.

## One-time setup

The API stub JAR is checked into the repo at `java/lib/cprover-api-6.9.0.jar`. Install it into your local Maven repository:

```bash
mvn install:install-file \
  -Dfile=java/lib/cprover-api-6.9.0.jar \
  -DgroupId=org.cprover \
  -DartifactId=cprover-api \
  -Dversion=6.9.0 \
  -Dpackaging=jar \
  -DgeneratePom=true
```

## Building with the cprover module

Pass `-Pcprover` to include `bytecode-cprover` in the build:

```bash
cd java && mvn package -Pcprover
```

The default build (`mvn package`) continues to work without the JAR.
