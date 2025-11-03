CREATE DATABASE IF NOT EXISTS lpr_system DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE lpr_system;

CREATE TABLE IF NOT EXISTS plates (
    id INT AUTO_INCREMENT PRIMARY KEY,
    plate_number VARCHAR(50) NOT NULL,
    vehicle_name VARCHAR(100),
    model VARCHAR(100),
    color VARCHAR(50),
    seen_count INT DEFAULT 1,
    image_path VARCHAR(255),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- index for faster lookup by plate
CREATE INDEX idx_plate_number ON plates(plate_number);
