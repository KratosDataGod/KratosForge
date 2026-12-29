CREATE TABLE dim_customer (customer_key INTEGER, name VARCHAR);
INSERT INTO dim_customer VALUES (1, 'Avery'), (2, 'Blake'), (3, 'Casey');

CREATE TABLE dim_account (account_key INTEGER, account_no VARCHAR);
INSERT INTO dim_account VALUES (10, 'A-100'), (11, 'A-101'), (12, 'A-102');

CREATE TABLE fact_balance (account_key INTEGER, balance DECIMAL(12,2));
INSERT INTO fact_balance VALUES (10, 1000.00), (11, 500.00), (12, 250.00);

-- The holders extract: A-101 is joint (Avery and Blake), and one row is repeated.
CREATE TABLE stg_holders (account_no VARCHAR, holder_name VARCHAR);
INSERT INTO stg_holders VALUES ('A-100', 'Avery'), ('A-101', 'avery'), ('A-101', 'Blake'), ('A-101', 'Blake'),
                               ('A-102', 'CASEY');
