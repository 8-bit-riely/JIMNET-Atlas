-- SQLite. The database is Data/atlas.sqlite.
-- Compare a named dimension basis and avoid mixing beam with diameter.
SELECT country, name, length_m, width_m, scope
FROM profiles WHERE width_basis = 'Beam / breadth' AND length_m IS NOT NULL
ORDER BY country, name;

-- Follow every published displacement reading, including conflicting ones.
SELECT id, name, field, value, unit, qualifier, original, publisher, date, locator, url
FROM evidence WHERE lower(field) LIKE '%displacement%' AND status = 'Documented'
ORDER BY id, field, source;

-- Review fixtures, lighting examples and the limits of the evidence.
SELECT id, field, value, unit, qualifier, source, locator, url
FROM evidence WHERE field IN ('Fixture count','Interior lighting','Interior lighting power')
AND id IN ('AU1','US4','GB3') ORDER BY id, field;

-- JIM pass 3 selected the June report. Match the public digest to F0796.
SELECT f.rowid, f.id, f.source, f.value, f.unit, f.locator, r.payload_sha256
FROM facts f JOIN retrievals r USING (source) JOIN sources s USING(source)
WHERE f.source='USJ' AND f.id='US1' AND f.field='Length'
  AND r.payload_sha256='sha256:' || s.sha256;

-- Look at sparse fields by class. Missing includes withheld comparisons.
SELECT field, count(DISTINCT id) AS profiles_missing
FROM facts WHERE status = 'Missing' GROUP BY field ORDER BY profiles_missing DESC;

