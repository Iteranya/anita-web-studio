// 1. Import Alpine and Plugins
import Alpine from '/static/vendor/alpine.esm.js';
import sort from '/static/vendor/alpine-sort.esm.js';

// 2. Import Managers
import notificationsStore from '/static/js/notifications.js';
import authManager from './alpine/authManager.js';

// 3. Register Plugins
Alpine.plugin(sort);

// 4. Register Store
Alpine.store('notifications', notificationsStore);

// 6. Register Components
Alpine.data('authManager', authManager);

// 7. Global Debugging (Optional)
window.Alpine = Alpine;

// 8. Start Alpine
Alpine.start();