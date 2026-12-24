-- SimMC strategic map auth / drawing schema (MySQL 8, utf8mb4)
CREATE TABLE IF NOT EXISTS users (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(32) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    qq VARCHAR(16) DEFAULT NULL COMMENT 'reserved / display QQ number if available',
    qq_openid VARCHAR(64) DEFAULT NULL COMMENT 'QQ Connect OAuth openid (official QQ identity)',
    qq_unionid VARCHAR(64) DEFAULT NULL,
    qq_nickname VARCHAR(64) DEFAULT NULL,
    qq_status ENUM('none', 'approved') NOT NULL DEFAULT 'none',
    qq_verified_at DATETIME DEFAULT NULL,
    qq_verified_by VARCHAR(32) DEFAULT NULL,
    role ENUM('guest', 'member', 'admin') NOT NULL DEFAULT 'guest',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    last_login_at DATETIME DEFAULT NULL,
    UNIQUE KEY uq_users_username (username),
    UNIQUE KEY uq_users_qq (qq),
    UNIQUE KEY uq_users_qq_openid (qq_openid)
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

CREATE TABLE IF NOT EXISTS oauth_states (
    state_hash CHAR(64) PRIMARY KEY,
    user_id INT UNSIGNED NOT NULL,
    next_path VARCHAR(255) NOT NULL DEFAULT '/',
    expires_at DATETIME NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_oauth_expires (expires_at),
    CONSTRAINT fk_oauth_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS drawings (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id INT UNSIGNED DEFAULT NULL,
    username VARCHAR(32) NOT NULL,
    kind ENUM('arrow', 'line', 'freehand', 'emoji') NOT NULL,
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
