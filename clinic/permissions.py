from rest_framework.permissions import BasePermission, SAFE_METHODS


class StaffOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        # 允许公开读取，新增、修改和删除需要员工权限。
        return request.method in SAFE_METHODS or bool(
            request.user and request.user.is_staff
        )
