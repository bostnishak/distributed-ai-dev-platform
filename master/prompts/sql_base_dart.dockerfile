FROM dart:3.5
RUN apt-get update && apt-get install -y --no-install-recommends libsqlite3-0 libsqlite3-dev && rm -rf /var/lib/apt/lists/*
ENV PUB_CACHE=/deps/pub-cache
WORKDIR /deps
RUN printf 'name: app\nenvironment:\n  sdk: ">=3.5.0 <4.0.0"\ndependencies:\n  sqlite3: 2.4.7\n' > pubspec.yaml && dart pub get \
 && printf 'import "package:sqlite3/sqlite3.dart";\nvoid main(){ sqlite3.openInMemory().dispose(); }\n' > warm.dart && dart run warm.dart && rm warm.dart && chmod -R a+rwX /deps
