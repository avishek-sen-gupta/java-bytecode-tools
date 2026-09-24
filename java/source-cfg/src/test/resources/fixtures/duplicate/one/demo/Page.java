package demo;

public class Page extends Base {
  public String action() {
    return getBean("x").toString();
  }
}
