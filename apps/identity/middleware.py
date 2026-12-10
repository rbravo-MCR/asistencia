from django.shortcuts import redirect
from django.utils.deprecation import MiddlewareMixin


class ProvisionalPasswordMiddleware(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        if (
            request.user.is_authenticated
            and request.user.must_change_password
            and request.resolver_match.view_name not in {"first_password", "logout"}
        ):
            return redirect("first_password")
        return None
