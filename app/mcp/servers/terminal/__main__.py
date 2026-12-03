import sys

from app.mcp.servers.base import main
from app.mcp.servers.terminal import DEFINITION

if __name__ == "__main__":
    sys.exit(main(DEFINITION))
