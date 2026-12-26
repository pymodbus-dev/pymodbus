#!/bin/bash
rm -rf examples/__pycache__
zip -9 doc/source/_static/examples.zip examples/*
tar -czf doc/source/_static/examples.tgz examples
pushd doc
sphinx-build -M html "." "../build/html" 
popd
