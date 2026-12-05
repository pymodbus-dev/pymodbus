#!/bin/bash

set -e

git log --oneline $1..HEAD | sed -e 's/^\w*\ */* /' > commit.log
git log --pretty="%an" v3.0.0..HEAD >> /tmp/authors
git log --format="%(trailers:key=Co-authored-by)" v3.0.0..HEAD | grep 'Co-auth' | sed -e 's/ <.*$//' -e 's/Co-authored-by: //' >> /tmp/authors
sort -uf < /tmp/authors > authors.log
