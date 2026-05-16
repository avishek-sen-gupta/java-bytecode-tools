% prolog/test-fixtures/type_simplify_input.pl
% Minimal factbase for testing pass01_type_simplify.
% Exercises: java.lang.* simplification, non-java.lang unchanged, referential integrity.

:- discontiguous type/3, type_arg/3.
:- discontiguous method_id/2, method_class/2, method_name/2.
:- discontiguous method_return_type/2, method_param_type/3.
:- discontiguous class_id/2, class_package/2, class_short_name/2.
:- discontiguous field_id/2, field_class/2, field_name/2, field_type/2.
:- discontiguous entry_point/1.

% Types that should be simplified (java.lang.* → short name)
type(t1,class,"java.lang.String").
type(t2,class,"java.lang.Object").
type(t3,class,"java.lang.Integer").

% Types that should NOT be simplified
type(t4,primitive,"int").
type(t5,class,"com.example.OrderService").

% Parameterized type with a java.lang type arg (type_arg refs type IDs — unchanged)
type(t6,parameterized,"java.util.List").
type_arg(t6,0,t1).

% References to type IDs — should be unchanged after pass
method_id(m1,"<com.example.OrderService: java.lang.String process(int)>").
method_class(m1,c1).
method_name(m1,"process").
method_return_type(m1,t1).
method_param_type(m1,0,t4).

class_id(c1,"com.example.OrderService").
class_package(c1,"com.example").
class_short_name(c1,"OrderService").

field_id(f1,"<com.example.OrderService: java.lang.String name>").
field_class(f1,c1).
field_name(f1,"name").
field_type(f1,t1).

entry_point(m1).
