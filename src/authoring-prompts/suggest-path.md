Suggest a path that answers the author's question. Use one of the supplied connections or an ordered sequence in which each connection leads to the next.

Return one JSON object with three properties:

- `steps`: the exact connection IDs in traversal order. Use an empty array if the supplied connections cannot answer the question.
- `label`: a short name for the path.
- `guidance`: explain how the Assistant can use the path to answer the question.
