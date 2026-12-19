"""
MySQL driver loader.

ComplyTrack uses PyMySQL (pure Python - installs on every Windows/Python
version without a C compiler). If the faster C driver `mysqlclient` is
installed, Django uses that instead automatically.
"""


def install():
    try:
        import MySQLdb  # noqa: F401  (mysqlclient is installed - use it)
        return "mysqlclient"
    except ImportError:
        pass
    try:
        import pymysql
    except Exception as error:  # make the real problem visible
        import sys
        print(f"ComplyTrack: could not import PyMySQL: {error!r}", file=sys.stderr)
        return None
    # Django checks the mysqlclient version number; PyMySQL is API compatible.
    pymysql.version_info = (2, 2, 1, "final", 0)
    pymysql.install_as_MySQLdb()
    return "pymysql"
