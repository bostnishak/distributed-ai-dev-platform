FROM eclipse-temurin:21-jdk-alpine
RUN apk add --no-cache bash && mkdir /deps && cd /deps \
 && wget -q https://repo1.maven.org/maven2/org/apache/groovy/groovy-binary/4.0.24/groovy-binary-4.0.24.zip && unzip -q groovy-binary-4.0.24.zip -d /opt && mv /opt/groovy-4.0.24 /opt/groovy && rm groovy-binary-4.0.24.zip \
 && wget -q -O sqlite-jdbc.jar https://repo1.maven.org/maven2/org/xerial/sqlite-jdbc/3.47.1.0/sqlite-jdbc-3.47.1.0.jar \
 && wget -q -O slf4j-api.jar https://repo1.maven.org/maven2/org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar \
 && chmod -R a+rX /deps /opt/groovy
ENV PATH=/opt/groovy/bin:$PATH
