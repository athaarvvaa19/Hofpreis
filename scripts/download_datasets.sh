#!/usr/bin/env bash
# Download the open datasets into datasets/raw/ (run from the HofPreis folder).
set -euo pipefail
mkdir -p datasets/raw
cd datasets/raw
[ -d german-supermarket-prices ] || git clone --depth 1 https://github.com/loukesio/german-supermarket-prices.git
[ -d rewe-price-data ] || git clone --depth 1 https://github.com/L480/rewe-price-data.git
echo "Done. Licences: german-supermarket-prices = ODbL 1.0; rewe-price-data code = Apache-2.0."
