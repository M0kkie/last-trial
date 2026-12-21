document.addEventListener('DOMContentLoaded', () => {
    // Здесь сейчас минимальный код, но есть задел на будущее (сокеты, всплывающие модалки и т.п.)

    // Пример: если когда‑то решишь показывать кастомную модалку "Ведущий закрыл комнату",
    // можно будет добавить обработчик события здесь.

    // Для наглядности оставим небольшой UX‑штрих:
    // подсвечивать слоты при наведении, если по ним можно кликнуть (кнопка "Занять место").

    document.querySelectorAll('.slot-item').forEach(slot => {
        const canTakeBtn = slot.querySelector('form[action*="take_slot"] button');
        if (canTakeBtn) {
            slot.classList.add('slot-hoverable');
            slot.addEventListener('mouseenter', () => {
                slot.classList.add('slot-hover');
            });
            slot.addEventListener('mouseleave', () => {
                slot.classList.remove('slot-hover');
            });
        }
    });
});