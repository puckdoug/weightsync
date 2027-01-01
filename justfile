set positional-arguments

# This list
default:
  @just --list

# Run checks - ruff, ty and permissions
check:
  just ruff
  just ty

# Run lints
ruff:
  OSTYPE=`uname` . .venv/bin/activate ; ruff check src tests

# Type checker
ty:
  OSTYPE=`uname` . .venv/bin/activate ; ty check src tests

# Run the core, MCP, and drsweb regression suites
pytest *ARGS:
  OSTYPE=`uname` . .venv/bin/activate ; pytest tests "$@"

# for convenience
test *ARGS:
  just pytest "$@"
