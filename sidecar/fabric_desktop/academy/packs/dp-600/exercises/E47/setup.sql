CREATE TABLE dim_customer (customer_sk INTEGER, customer_code VARCHAR, city VARCHAR, segment VARCHAR,
                           valid_from DATE, valid_to DATE, is_current BOOLEAN);
INSERT INTO dim_customer VALUES
    (1, 'C1', 'Albany', 'Retail', DATE '2024-01-01', DATE '9999-12-31', true),
    (2, 'C2', 'Boston', 'Retail', DATE '2024-01-01', DATE '9999-12-31', true),
    (3, 'C4', 'Denver', 'SMB', DATE '2024-06-01', DATE '9999-12-31', true);

CREATE TABLE stg_customer (customer_code VARCHAR, city VARCHAR, segment VARCHAR);
INSERT INTO stg_customer VALUES ('C1', 'Chicago', 'Retail'), ('C2', 'Boston', 'Enterprise'),
                                ('C3', 'Austin', 'SMB'), ('C4', 'Denver', 'SMB');
