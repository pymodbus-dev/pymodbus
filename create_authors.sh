#!/bin/bash

set -e

git log --oneline $1..HEAD | sed -e 's/^\w*\ */* /' > commit.log
grep '^- ' AUTHORS.rst | sed -e 's/^- //' > /tmp/authors
git log --pretty="%an" v3.0.0..HEAD >> /tmp/authors
git log --format="%(trailers:key=Co-authored-by)" v3.0.0..HEAD | grep 'Co-auth' | sed -e 's/ <.*$//' -e 's/Co-authored-by: //' >> /tmp/authors
sort -uf < /tmp/authors | sed -e 's/^/- /' > /tmp/authors.log
echo "Authors
=======
All these versions would not be possible without volunteers!

This is a complete list for the third major version.

A big \"thank you\" to everybody who helped out.

Pymodbus version 3 family
-------------------------
Thanks to

" > AUTHORS.rst
cat /tmp/authors.log >> AUTHORS.rst