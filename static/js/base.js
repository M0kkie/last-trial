// Помощники для модалки авторизации
function showAuthModal() {
    const modal = document.getElementById('auth-modal');
    if (!modal) return;
    modal.classList.add('show');
}

function hideAuthModal() {
    const modal = document.getElementById('auth-modal');
    if (!modal) return;
    modal.classList.remove('show');
    // небольшой таймаут, чтобы после анимации убрать display=None (но у нас это через класс)
}

// Инициализация после загрузки DOM
document.addEventListener('DOMContentLoaded', () => {
    const openAuthBtn = document.getElementById('open-auth-btn');
    const modal = document.getElementById('auth-modal');
    const container = document.getElementById('container');
    const registerBtn = document.getElementById('register');
    const loginBtn = document.getElementById('login');

    // Кнопка "Войти" в шапке
    if (openAuthBtn) {
        openAuthBtn.addEventListener('click', () => {
            showAuthModal();
        });
    }

    // Переключение между регистрацией и авторизацией
    if (registerBtn && container) {
        registerBtn.addEventListener('click', () => {
            container.classList.add('active');
        });
    }

    if (loginBtn && container) {
        loginBtn.addEventListener('click', () => {
            container.classList.remove('active');
        });
    }

    // Закрытие модалки по клику на фон
    if (modal) {
        window.addEventListener('click', (event) => {
            if (event.target === modal) {
                hideAuthModal();
            }
        });
    }

    // Выпадающее меню пользователя
    const userMenuToggle = document.getElementById('user-menu-toggle');
    const userDropdown = document.getElementById('user-dropdown');

    if (userMenuToggle && userDropdown) {
        userMenuToggle.addEventListener('click', (e) => {
            e.stopPropagation();
            const isVisible = userDropdown.style.display === 'flex';
            userDropdown.style.display = isVisible ? 'none' : 'flex';
        });

        // Закрывать меню при клике вне
        document.addEventListener('click', () => {
            userDropdown.style.display = 'none';
        });

        // Не закрывать меню, если кликаем внутри
        userDropdown.addEventListener('click', (e) => {
            e.stopPropagation();
        });
    }

    // Перехват формы создания комнаты на главной
    const createRoomForm = document.getElementById('create-room-form');
    if (createRoomForm) {
        createRoomForm.addEventListener('submit', (e) => {
            const isAuthenticated = document.body.dataset.auth === '1';
            if (!isAuthenticated) {
                e.preventDefault();
                showAuthModal();
            }
        });
    }

    document.querySelectorAll('.enter-room-btn, .join-room-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
        const isAuthenticated = document.body.dataset.auth === '1';
        if (!isAuthenticated) {
            e.preventDefault();
            showAuthModal();
        } else {
            const roomId = btn.getAttribute('data-room-id');
            if (roomId) {
                window.location.href = `/join/${roomId}`;
                }
            }
        });
    });
});