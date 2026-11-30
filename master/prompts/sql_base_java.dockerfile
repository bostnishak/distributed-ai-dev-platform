FROM eclipse-temurin:21-jdk-alpine
RUN mkdir /deps && cd /deps \
 && wget -q https://repo1.maven.org/maven2/org/xerial/sqlite-jdbc/3.47.1.0/sqlite-jdbc-3.47.1.0.jar \
 && wget -q https://repo1.maven.org/maven2/org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar \
 && chmod -R a+rX /deps
