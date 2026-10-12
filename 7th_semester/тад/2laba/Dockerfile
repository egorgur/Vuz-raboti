FROM apache/hadoop:3 AS hadoop

FROM eclipse-temurin:11-jre
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=hadoop /opt/hadoop /opt/hadoop
ENV HADOOP_HOME=/opt/hadoop \
    PATH=/opt/hadoop/bin:$PATH
