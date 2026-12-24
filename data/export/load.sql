COPY companies FROM 'F:/Claude/mgterminal/data/export/companies.parquet' (FORMAT 'parquet', COMPRESSION 'ZSTD');
COPY filings FROM 'F:/Claude/mgterminal/data/export/filings.parquet' (FORMAT 'parquet', COMPRESSION 'ZSTD');
COPY relationships FROM 'F:/Claude/mgterminal/data/export/relationships.parquet' (FORMAT 'parquet', COMPRESSION 'ZSTD');
