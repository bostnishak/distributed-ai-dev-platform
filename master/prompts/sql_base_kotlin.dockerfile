FROM eclipse-temurin:21-jdk-alpine
RUN apk add --no-cache bash && mkdir /deps && cd /deps \
 && wget -q https://github.com/JetBrains/kotlin/releases/download/v2.0.21/kotlin-compiler-2.0.21.zip && unzip -q kotlin-compiler-2.0.21.zip -d /opt && rm kotlin-compiler-2.0.21.zip \
 && wget -q -O sqlite-jdbc.jar https://repo1.maven.org/maven2/org/xerial/sqlite-jdbc/3.47.1.0/sqlite-jdbc-3.47.1.0.jar \
 && wget -q -O slf4j-api.jar https://repo1.maven.org/maven2/org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar \
 && wget -q -O json.jar https://repo1.maven.org/maven2/org/json/json/20240303/json-20240303.jar \
 && chmod -R a+rX /deps /opt/kotlinc
ENV PATH=/opt/kotlinc/bin:$PATH
