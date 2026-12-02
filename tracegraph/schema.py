"""Graph schema for TraceGraph, stored in Relate (pinned: relate-db 1.5.0).

Nodes
-----
Test     {name, file}                       a pytest test function
Function {name, module, file}               a function in the codebase
File     {path}                             a source file
Commit   {hash, message, author, timestamp} a git commit (timestamp = epoch s)
Issue    {id, title, body, status}          an issue from issues.json

Edges
-----
(Test)-[:EXERCISES]->(Function)        the test calls the function
(Function)-[:CALLS]->(Function)        the function calls the function
(Function)-[:DEFINED_IN]->(File)       the function lives in the file
(Commit)-[:TOUCHED]->(File)           the commit changed the file
(Function)-[:CHANGED_IN]->(Commit)    the function's file was touched by
                                       the commit (file-level baseline;
                                       line-level blame is a TODO)
(Issue)-[:MENTIONS]->(Function)       the issue text names the function
(Issue)-[:ABOUT]->(File)              the issue text names the file

The triage question "what changed that could have broken this test?"
is then one traversal:

    (Test)-[:EXERCISES]->(Function)-[:CHANGED_IN]->(Commit)

with the path returned as evidence.
"""

# Idempotent node/edge creation. Relate speaks Cypher; MERGE keeps a
# re-ingest of the same repo from duplicating nodes.
MERGE_TEST = """
MERGE (t:Test {name: $name})
SET t.file = $file
"""

MERGE_FUNCTION = """
MERGE (f:Function {name: $name, module: $module})
SET f.file = $file
"""

MERGE_FILE = """
MERGE (f:File {path: $path})
"""

MERGE_COMMIT = """
MERGE (c:Commit {hash: $hash})
SET c.message = $message, c.author = $author, c.timestamp = $timestamp
"""

MERGE_ISSUE = """
MERGE (i:Issue {id: $id})
SET i.title = $title, i.body = $body, i.status = $status
"""

LINK_EXERCISES = """
MATCH (t:Test {name: $test}), (f:Function {name: $func, module: $module})
MERGE (t)-[:EXERCISES]->(f)
"""

LINK_CALLS = """
MATCH (a:Function {name: $src, module: $src_module}),
      (b:Function {name: $dst, module: $dst_module})
MERGE (a)-[:CALLS]->(b)
"""

LINK_DEFINED_IN = """
MATCH (f:Function {name: $func, module: $module}), (file:File {path: $path})
MERGE (f)-[:DEFINED_IN]->(file)
"""

LINK_TOUCHED = """
MATCH (c:Commit {hash: $hash}), (file:File {path: $path})
MERGE (c)-[:TOUCHED]->(file)
"""

LINK_CHANGED_IN = """
MATCH (f:Function {name: $func, module: $module}), (c:Commit {hash: $hash})
MERGE (f)-[:CHANGED_IN]->(c)
"""

LINK_MENTIONS = """
MATCH (i:Issue {id: $issue}), (f:Function {name: $func, module: $module})
MERGE (i)-[:MENTIONS]->(f)
"""

LINK_ABOUT = """
MATCH (i:Issue {id: $issue}), (file:File {path: $path})
MERGE (i)-[:ABOUT]->(file)
"""
