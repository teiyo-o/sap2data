#!/bin/bash
# score.sh FOLDER [llm] [parts]: failures are counted for every trick of a mixture
cd ~/Projects/sap2data; S=$HOME/sap-test-work; P=${3:-8}; O=$S/out_$(basename $1); mkdir -p $O; rm -f $O/p*.txt
for n in $(seq 0 $((P-1))); do docker run --rm --network none --memory 2g -v $PWD:/app:ro -v $S:$S:ro -v $S/cache2:$S/cache2 --user $(id -u) --tmpfs /tmp/x --entrypoint python sap2data -W ignore $S/score.py $S/$(basename $1) $n $P $2 > $O/p$n.txt 2>&1 & done; wait
cat $O/p*.txt | grep -E "^(OK|WRONG|SILENT|CRASH) " > $O/all; grep -vhE "^(OK|WRONG|SILENT|CRASH) " $O/p*.txt | head -5
awk '{c[$1]++; n=split($2,T,"+"); for(i=1;i<=n;i++){t[T[i]]++; if($1=="OK")k[T[i]]++; if($1=="SILENT")s[T[i]]++}} END{printf "right %d of %d, honest %d, SILENT %d, crash %d\n",c["OK"],NR,c["WRONG"],c["SILENT"],c["CRASH"]; for(i in t) if(k[i]<t[i]) printf "%s %d/%d%s; ",i,k[i],t[i],s[i]?" s"s[i]:""; print ""}' $O/all
