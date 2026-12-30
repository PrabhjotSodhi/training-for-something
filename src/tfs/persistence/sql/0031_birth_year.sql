ALTER TABLE profile ADD COLUMN birth_year INTEGER CHECK (birth_year BETWEEN 1900 AND 2100);
ALTER TABLE profile ADD COLUMN reference_sex TEXT CHECK (reference_sex IN ('female', 'male'));
