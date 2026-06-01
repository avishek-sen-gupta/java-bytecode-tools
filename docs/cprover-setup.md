# CProver / JBMC Integration Setup

The `bytecode-cprover` module provides integration with [CBMC/JBMC](https://www.cprover.org/jbmc/) via the CProver API. It is **not built by default** — the standard `mvn package` build has no dependency on it.

## When you need this

Only if you are working with code that calls `org.cprover.CProver` methods (e.g. `assume`, `nondetInt`). The `bytecode-cprover` module contains `JbmcTest.java` as an example.

## One-time setup

Install CBMC (macOS):

```bash
brew install cbmc
```

Then install the API JAR into your local Maven repository. You can use either the repo copy or the one that ships with Homebrew:

```bash
# Option A — use the JAR checked into this repo
mvn install:install-file \
  -Dfile=java/lib/cprover-api-6.9.0.jar \
  -DgroupId=org.cprover \
  -DartifactId=cprover-api \
  -Dversion=6.9.0 \
  -Dpackaging=jar \
  -DgeneratePom=true

# Option B — use the JAR from your Homebrew installation
mvn install:install-file \
  -Dfile=$(brew --prefix cbmc)/libexec/lib/cprover-api.jar \
  -DgroupId=org.cprover \
  -DartifactId=cprover-api \
  -Dversion=6.9.0 \
  -Dpackaging=jar \
  -DgeneratePom=true
```

The API stub JAR is also checked into the repo at `java/lib/cprover-api-6.9.0.jar` for reference.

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
