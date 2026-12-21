USE bookstore_db;
UPDATE users
SET password_hash = '$2b$12$lMh1XlilRbnka1gZRBjaJeah9oOPtXRr/COM/dDf1Rbis4rA7UO3y'
WHERE email = 'admin@bookstore.local';
