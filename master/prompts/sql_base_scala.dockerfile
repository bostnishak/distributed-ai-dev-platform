FROM eclipse-temurin:21-jdk-alpine
RUN apk add --no-cache bash && mkdir /deps && cd /deps \
 && wget -q https://github.com/scala/scala3/releases/download/3.3.4/scala3-3.3.4.tar.gz && tar xzf scala3-3.3.4.tar.gz -C /opt && mv /opt/scala3-3.3.4 /opt/scala3 && rm scala3-3.3.4.tar.gz \
 && wget -q -O sqlite-jdbc.jar https://repo1.maven.org/maven2/org/xerial/sqlite-jdbc/3.47.1.0/sqlite-jdbc-3.47.1.0.jar \
 && wget -q -O slf4j-api.jar https://repo1.maven.org/maven2/org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16.jar \
 && wget -q -O json.jar https://repo1.maven.org/maven2/org/json/json/20240303/json-20240303.jar \
 && chmod -R a+rX /deps /opt/scala3
ENV PATH=/opt/scala3/bin:$PATH
