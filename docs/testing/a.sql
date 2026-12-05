-- 1. USERS 
CREATE TABLE USERS (
    user_id INT PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    role VARCHAR(20) CHECK (role IN ('Volunteer', 'Organizer'))
);

-- 2. PROJECTS 
CREATE TABLE PROJECTS (
    project_id INT PRIMARY KEY,
    title VARCHAR(100) NOT NULL,
    location VARCHAR(100) NOT NULL,
    required_volunteers INT NOT NULL
);

-- 3. REGISTRATIONS 
CREATE TABLE REGISTRATIONS (
    registration_id INT PRIMARY KEY,
    user_id INT,
    project_id INT,
    registration_date DATE NOT NULL,
    status VARCHAR(20) CHECK (status IN ('Approved', 'Pending', 'Rejected')),
    FOREIGN KEY (user_id) REFERENCES USERS(user_id) ON DELETE CASCADE,
    FOREIGN KEY (project_id) REFERENCES PROJECTS(project_id) ON DELETE CASCADE
);

-- (Sample Data)

-- USERS dataset
INSERT INTO USERS (user_id, full_name, email, role) VALUES
(101, 'Aliya Nurpeisova', 'aliya@mail.com', 'Volunteer'),
(102, 'Arman Saparov', 'arman@mail.com', 'Volunteer'),
(103, 'Dinara Zhaksylyk', 'dinara@mail.com', 'Volunteer'),
(104, 'Kairat Omarov', 'kairat@mail.com', 'Organizer'),
(105, 'Madina Alimova', 'madina@mail.com', 'Volunteer');

-- PROJECTS dataset
INSERT INTO PROJECTS (project_id, title, location, required_volunteers) VALUES
(501, 'Eco Clean City', 'Central Park', 20),
(502, 'Charity Marathon Support', 'Astana Arena', 15),
(503, 'Tree Planting 2026', 'Botanical Garden', 30);

-- REGISTRATIONS dataset 
INSERT INTO REGISTRATIONS (registration_id, user_id, project_id, registration_date, status) VALUES
(1, 101, 501, '2026-10-01', 'Approved'),
(2, 102, 501, '2026-10-02', 'Approved'),
(3, 103, 502, '2026-10-03', 'Pending'),
(4, 101, 503, '2026-10-04', 'Approved'),
(5, 105, 503, '2026-10-05', 'Approved');