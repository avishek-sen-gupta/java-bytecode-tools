<%-- E2E fixture: an EL action bound to a bean method that invokes the SAME callee twice
     on ONE source line. That is the case whose absence let the call-site collapse survive
     unnoticed; jspmap must carry both call sites through, not one. --%>
<html>
<body>
  <h:form>
    <h:commandButton value="Go" action="#{callSiteFixture.sameLineTwiceAction}" />
  </h:form>
</body>
</html>
