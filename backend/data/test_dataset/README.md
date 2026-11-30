# DATA_SOURCE: LABELED_TEST_DATASET

Entirely synthetic. No real people. Not LinkedIn data. Names are numbered placeholders and URLs use the reserved `example.invalid` domain. Never present these records as real leads.

`dataset.json` contains five posts, 50 fictional commenters, and 76 comments. The posts are deliberately not ordered by date in the file; the adapter sorts them at discovery. The fixture includes one phrase variant and one incomplete post. There is no live search, semantic matching, or deduplication at this step: the adapter flags variant and nonmatching candidates, and returns one record per comment for later pipeline processing.

Seeded cases are identified with an optional `_test_case` list on comment rows. The loader strips that metadata before creating `CommentRecord` objects. The fake email, fake phone, long text, and unusual formatting are intentional raw fixtures; the loader sanitizes text before returning it. The prompt-injection fixture is plain text, never executed.
