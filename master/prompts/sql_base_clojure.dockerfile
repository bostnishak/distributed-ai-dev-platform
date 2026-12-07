FROM eclipse-temurin:21-jdk-alpine
RUN mkdir /deps && cd /deps \
 && wget -q https://repo1.maven.org/maven2/org/clojure/clojure/1.12.0/clojure-1.12.0.jar \
 && wget -q https://repo1.maven.org/maven2/org/clojure/spec.alpha/0.5.238/spec.alpha-0.5.238.jar \
 && wget -q https://repo1.maven.org/maven2/org/clojure/core.specs.alpha/0.4.74/core.specs.alpha-0.4.74.jar \
 && wget -q https://repo1.maven.org/maven2/org/clojure/data.json/2.5.0/data.json-2.5.0.jar \
 && wget -q -O sqlite-jdbc.jar https://repo1.maven.org/maven2/org/xerial/sqlite-jdbc/3.47.1.0/sqlite-jdbc-3.47.1.0.jar \
 && wget -q -O slf4j-api.jar https://repo1.maven.org/maven2/org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar \
 && chmod -R a+rX /deps
