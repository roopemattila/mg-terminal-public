CREATE TABLE companies(id VARCHAR PRIMARY KEY, "name" VARCHAR NOT NULL, ticker VARCHAR, cik BIGINT, sector VARCHAR);;
CREATE TABLE filings(filing_id VARCHAR PRIMARY KEY, cik BIGINT, ticker VARCHAR, form VARCHAR, filing_date DATE, report_date DATE, fiscal_year INTEGER, url VARCHAR, processed_at TIMESTAMP DEFAULT(current_timestamp));;
CREATE TABLE relationships(rel_id VARCHAR PRIMARY KEY, source_id VARCHAR NOT NULL, target_id VARCHAR NOT NULL, "type" VARCHAR NOT NULL, share_pct DOUBLE, evidence VARCHAR NOT NULL, filing_id VARCHAR NOT NULL, fiscal_year INTEGER, confidence DOUBLE, section VARCHAR, created_at TIMESTAMP DEFAULT(current_timestamp));;
CREATE INDEX idx_rel_source ON relationships(source_id);;
CREATE INDEX idx_rel_target ON relationships(target_id);;

