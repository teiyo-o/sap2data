#!/bin/bash
# score.sh FOLDER [llm] [workers]
source "$(dirname "$0")/common.sh"
name=$(basename "$1")
P=${3:-1}
[[ $name =~ ^[a-zA-Z0-9_-]+$ && $P =~ ^[1-9][0-9]*$ ]] || exit 2
O="$S/out_$name"
mkdir -p "$O" "$S/cache2"
logs=()
workers=()
for ((n=0; n<P; n++)); do
  logs+=("$O/p$n.txt")
  dev_python -W ignore tools/dev/score.py "tests/output/$name" "$n" "$P" ${2:+"$2"} > "$O/p$n.txt" 2>&1 &
  workers+=("$!")
done
failed=0
for pid in "${workers[@]}"; do wait "$pid" || failed=1; done
if ((failed)); then echo "Scoring failed. See $O" >&2; exit 1; fi
grep -hE "^(OK|WRONG|SILENT|CRASH) " "${logs[@]}" > "$O/all"
grep -vhE "^(OK|WRONG|SILENT|CRASH) " "${logs[@]}" | head -5 || true
awk '{c[$1]++; n=split($2,T,"+"); for(i=1;i<=n;i++){t[T[i]]++; if($1=="OK")k[T[i]]++; if($1=="SILENT")s[T[i]]++}} END{printf "right %d of %d, honest %d, SILENT %d, crash %d\n",c["OK"],NR,c["WRONG"],c["SILENT"],c["CRASH"]; for(i in t) if(k[i]<t[i]) printf "%s %d/%d%s; ",i,k[i],t[i],s[i]?" s"s[i]:""; print ""}' "$O/all"
