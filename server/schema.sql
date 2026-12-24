-- SimMC strategic map auth / drawing schema (MySQL 8, utf8mb4)
CREATE TABLE IF NOT EXISTS users (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(32) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('guest', 'member', 'admin') NOT NULL DEFAULT 'guest',
    can_view_coords TINYINT(1) NOT NULL DEFAULT 0,
    can_draw TINYINT(1) NOT NULL DEFAULT 0,
    can_manage TINYINT(1) NOT NULL DEFAULT 0,
    is_owner TINYINT(1) NOT NULL DEFAULT 0,
    disabled TINYINT(1) NOT NULL DEFAULT 0,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    last_login_at DATETIME DEFAULT NULL,
    UNIQUE KEY uq_users_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS sessions (
    token_hash CHAR(64) PRIMARY KEY,
    user_id INT UNSIGNED NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME NOT NULL,
    ip VARCHAR(64) DEFAULT NULL,
    user_agent VARCHAR(255) DEFAULT NULL,
    KEY idx_sessions_user (user_id),
    KEY idx_sessions_expires (expires_at),
    CONSTRAINT fk_sessions_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS drawings (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id INT UNSIGNED DEFAULT NULL,
    username VARCHAR(32) NOT NULL,
    kind ENUM('arrow', 'line', 'freehand', 'emoji', 'parcel', 'text', 'rect') NOT NULL,
    color CHAR(7) NOT NULL DEFAULT '#e53935',
    width TINYINT UNSIGNED NOT NULL DEFAULT 4,
    emoji VARCHAR(16) DEFAULT NULL,
    size SMALLINT UNSIGNED DEFAULT NULL,
    geometry JSON NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_drawings_created (created_at),
    KEY idx_drawings_user (user_id),
    CONSTRAINT fk_drawings_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS drawing_logs (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    drawing_id BIGINT UNSIGNED DEFAULT NULL,
    user_id INT UNSIGNED DEFAULT NULL,
    username VARCHAR(32) NOT NULL,
    action ENUM('create', 'delete') NOT NULL,
    kind VARCHAR(16) NOT NULL,
    color CHAR(7) NOT NULL DEFAULT '#e53935',
    geometry JSON NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_logs_time (created_at),
    KEY idx_logs_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS admin_logs (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    actor_id INT UNSIGNED DEFAULT NULL,
    actor_username VARCHAR(32) NOT NULL,
    action VARCHAR(32) NOT NULL,
    target_user_id INT UNSIGNED DEFAULT NULL,
    target_username VARCHAR(32) DEFAULT NULL,
    detail VARCHAR(512) DEFAULT NULL,
    ip VARCHAR(64) DEFAULT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_admin_logs_time (created_at),
    KEY idx_admin_logs_actor (actor_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS settings (
    k VARCHAR(64) PRIMARY KEY,
    v VARCHAR(255) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
