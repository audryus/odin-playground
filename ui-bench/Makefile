SKALD_REPO := https://github.com/BuLEEto/Skald.git
SKALD_DIR  := vendor/Skald

.PHONY: all deps update build run measure clean

all: build

# Clones Skald into vendor/ (only if it is missing).
deps: $(SKALD_DIR)

$(SKALD_DIR):
	mkdir -p vendor
	git clone $(SKALD_REPO) $(SKALD_DIR)

# Updates Skald to the latest commit of its current branch.
update: deps
	git -C $(SKALD_DIR) pull --ff-only

build: deps
	./build.sh

run: deps
	./build.sh run

measure: build
	python3 measure.py ./build/ui-bench

clean:
	rm -rf build
