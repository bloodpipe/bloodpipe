# T13: spark.memory.fraction from the environment endpoint.
shs "/applications/$APP/environment" | jq -c '{answer:{"spark.memory.fraction":(.sparkProperties | map(select(.[0]=="spark.memory.fraction"))[0][1])}}'
